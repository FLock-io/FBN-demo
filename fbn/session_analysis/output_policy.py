"""Restricted submissions save by default; detailed archives require opt-in."""
from dataclasses import dataclass, replace
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import tempfile
from uuid import UUID

from fbn.shared.portable import restrict_to_owner


VERSION = "2"
# A fixed offset, because Windows has no time zone database.
SHANGHAI = timezone(timedelta(hours=8), "Asia/Shanghai")


class OutputPolicyError(ValueError):
    """A public, content-free output policy failure."""


@dataclass(frozen=True)
class OutputPolicy:
    save_submission: bool = True
    submission_path: object = None
    save_private_archive: bool = False
    private_archive_path: object = None
    submission_root: object = None
    session_name: object = None

    def validate(self, source_paths=()):
        if type(self.save_submission) is not bool or type(self.save_private_archive) is not bool:
            raise OutputPolicyError("invalid_save_permission")
        for enabled, destination in ((self.save_submission, self.submission_path),
                                     (self.save_private_archive, self.private_archive_path)):
            if destination is not None and not isinstance(destination, (str, os.PathLike)):
                raise OutputPolicyError("invalid_save_destination")
        if self.save_private_archive and self.private_archive_path is None:
            raise OutputPolicyError("save_destination_required")
        if self.submission_root is not None and not isinstance(self.submission_root, (str, os.PathLike)):
            raise OutputPolicyError("invalid_save_destination")
        if self.session_name is not None and not isinstance(self.session_name, str):
            raise OutputPolicyError("invalid_session_name")
        try:
            destinations = [Path(value).expanduser() for enabled, value in
                            ((self.save_submission, self.submission_path), (self.save_private_archive, self.private_archive_path)) if enabled and value is not None]
            if len(destinations) == 2 and _same_file(*destinations):
                raise OutputPolicyError("save_destinations_must_differ")
            if any(_same_file(destination, source) for destination in destinations for source in source_paths if source is not None):
                raise OutputPolicyError("output_conflicts_with_source")
        except OutputPolicyError:
            raise
        except (OSError, ValueError, RuntimeError):
            raise OutputPolicyError("invalid_save_destination") from None
        return self

    def resolve_submission(self, submission, session_file=None):
        """Choose one dated destination without creating directories or files."""
        self.validate()
        if not self.save_submission or self.submission_path is not None:
            return self
        from .submission import validate_submission
        validate_submission(submission)
        label = self.session_name
        if not label and session_file is not None:
            label = Path(session_file).stem
        label = _session_slug(label or "session")
        suffix = UUID(submission["record_id"]).hex[:12]
        directory = default_submission_directory(self.submission_root)
        return replace(self, submission_path=directory / (label + "-" + suffix + ".json")).validate()


def _is_managed_copy(application_root):
    """True inside a copy that an agent's plugin manager installed.

    An update replaces such a copy, so reports saved in it would be lost: Claude
    Code and Codex keep plugins under plugins/cache/, and pi keeps packages under
    its own git/ or npm/ folder.
    """
    parts = application_root.parts
    pairs = set(zip(parts, parts[1:]))
    if ("plugins", "cache") in pairs or "node_modules" in parts:
        return True
    pi_folders = {(".pi", "git"), (".pi", "npm")}
    if pi_folders & pairs or any(parts[i:i + 2] == (".pi", "agent") and parts[i + 2:i + 3] in {("git",), ("npm",)}
                                 for i in range(len(parts))):
        return True
    custom = os.environ.get("PI_CODING_AGENT_DIR")
    return bool(custom) and any(Path(custom).expanduser().resolve() / name in application_root.parents
                                for name in ("git", "npm"))


def default_submission_directory(root=None, moment=None):
    """Return the Asia/Shanghai daily directory in a checkout or portable bundle.

    An installed plugin saves in the user configuration folder instead.
    """
    if root is None:
        application_root = Path(__file__).resolve().parents[2]
        # Portable bundles place the maintained package under scripts/fbn/.
        if application_root.name == "scripts":
            application_root = application_root.parent
        if _is_managed_copy(application_root):
            from .upload_config import config_directory
            root = config_directory() / "reports"
        else:
            root = application_root / "data" / "local"
    elif not isinstance(root, (str, os.PathLike)):
        raise OutputPolicyError("invalid_save_destination")
    if moment is None:
        moment = datetime.now(SHANGHAI)
    elif not isinstance(moment, datetime):
        raise OutputPolicyError("invalid_save_date")
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=SHANGHAI)
    day = moment.astimezone(SHANGHAI).strftime("%Y-%m-%d")
    return Path(root).expanduser().absolute() / ("task-summary-" + day)


def _session_slug(value):
    # Keep a recognizable basename, never paths or transcript text. The limit
    # also bounds multi-byte filenames below common filesystem limits.
    name = str(value).replace("\\", "/").rsplit("/", 1)[-1]
    slug = "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in name)
    return "-".join(part for part in slug.split("-") if part)[:48].strip("-_") or "session"


def _same_file(left, right):
    left, right = Path(left).expanduser(), Path(right).expanduser()
    if left.resolve() == right.resolve():
        return True
    return left.exists() and right.exists() and os.path.samefile(left, right)


def _serialize(value):
    try:
        return (json.dumps(value, ensure_ascii=False, allow_nan=False,
                           sort_keys=True, indent=2) + "\n").encode("utf-8")
    except (ValueError, TypeError, UnicodeError):
        raise OutputPolicyError("output_serialization_failed") from None


def _stage_bytes(destination, encoded):
    descriptor, temporary = tempfile.mkstemp(prefix=".fbn-publish-", dir=str(destination.parent))
    try:
        with os.fdopen(descriptor, "wb") as stream:
            restrict_to_owner(stream.fileno())
            stream.write(encoded)
            stream.flush()
            os.fsync(stream.fileno())
        return Path(temporary)
    except BaseException:
        os.unlink(temporary)
        raise


def _signature(path):
    try:
        status = path.lstat()
    except FileNotFoundError:
        return None
    return (status.st_dev, status.st_ino, status.st_size, status.st_mtime_ns, status.st_ctime_ns)


def _publish_items(items):
    """Stage permitted outputs; restore previous versions on a failed commit.

    The caller's save policy must permit each output.
    No content file is created until every value validates and serializes. Each
    file replacement is atomic. If a later replacement fails, staged previous
    versions are restored before reporting failure.
    """
    prepared, committed, retained = [], [], set()
    for path, value, validator in items:
        if validator is not None:
            validator(value)
        prepared.append({"destination": Path(path).expanduser().absolute(), "encoded": _serialize(value),
                         "new": None, "backup": None, "signature": None, "validator": validator})
    try:
        for item in prepared:
            destination = item["destination"]
            if destination.is_symlink():
                raise OutputPolicyError("output_symlink_rejected")
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            item["signature"] = _signature(destination)
            previous = destination.read_bytes() if item["signature"] is not None else None
            if _signature(destination) != item["signature"]:
                raise OutputPolicyError("output_changed_during_publication")
            if previous is not None and item["validator"] is not None:
                try:
                    item["validator"](json.loads(previous))
                except Exception:
                    # A submission save cannot create a backup of an unrelated
                    # private file or overwrite a legacy detailed record.
                    raise OutputPolicyError("output_destination_contract_mismatch") from None
            item["new"] = _stage_bytes(destination, item.pop("encoded"))
            if previous is not None:
                item["backup"] = _stage_bytes(destination, previous)
        # Check every destination before promoting the first replacement.
        if any(_signature(item["destination"]) != item["signature"] for item in prepared):
            raise OutputPolicyError("output_changed_during_publication")
        for item in prepared:
            os.replace(item["new"], item["destination"])
            item["new"] = None
            committed.append(item)
        return [item["destination"] for item in prepared]
    except BaseException as error:
        rollback_failed = False
        for item in reversed(committed):
            try:
                if item["backup"] is None:
                    item["destination"].unlink()
                else:
                    os.replace(item["backup"], item["destination"])
                    item["backup"] = None
            except OSError:
                rollback_failed = True
                if item["backup"] is not None:
                    retained.add(item["backup"])
        if rollback_failed:
            raise OutputPolicyError("output_rollback_failed") from None
        if isinstance(error, (KeyboardInterrupt, GeneratorExit, SystemExit)):
            raise
        if isinstance(error, OutputPolicyError):
            raise
        if isinstance(error, PermissionError):
            raise OutputPolicyError("output_permission_denied") from None
        raise OutputPolicyError("output_publication_failed") from None
    finally:
        for item in prepared:
            for key in ("new", "backup"):
                temporary = item[key]
                if temporary is not None and temporary not in retained:
                    try:
                        temporary.unlink()
                    except OSError:
                        pass


def atomic_write_json(path, value, validator=None):
    return _publish_items([(path, value, validator)])[0]


def publish_outputs(submission, archive, policy, archive_validator=None):
    """Publish permitted submission/archive outputs after all validation."""
    from .submission import validate_submission
    policy = policy.resolve_submission(submission)
    items = []
    if policy.save_submission:
        items.append((policy.submission_path, submission, validate_submission))
    if policy.save_private_archive:
        if archive is None or archive_validator is None:
            raise OutputPolicyError("archive_validation_required")
        items.append((policy.private_archive_path, archive, archive_validator))
    _publish_items(items)
    return (Path(policy.submission_path) if policy.save_submission else None,
            Path(policy.private_archive_path) if policy.save_private_archive else None)


def save_submission_record(record, policy):
    from .submission import validate_submission
    policy = policy.resolve_submission(record)
    validate_submission(record)
    if not policy.save_submission:
        return None
    return atomic_write_json(policy.submission_path, record, validate_submission)
