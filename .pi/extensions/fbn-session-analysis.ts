// ## Glossary
// FBN: FLock Benchmark Network. pi: the coding-agent harness that loads this extension.
// Session file: pi's saved record of this conversation. Cutoff: the instant this command starts;
// later activity is excluded. Restricted submission: the validated FBN record without
// conversation text, quotes, identities or exact timestamps. Evaluator: the pinned Codex model
// that FBN runs separately; pi's own model is never used for the analysis. Upload mode: the
// person's choice (ask, auto or never) about sending saved restricted submissions to the FBN
// upload service; it is set with `python3 -m fbn upload`, never by this extension's arguments.
// Fingerprint: a value that identifies the exact report covered by an upload choice.
// Browser login: connecting this computer to an FBN account by approving it on the FBN site.
//
// Adds `/fbn-session-analysis` to pi. The command summarises the completed turns of the current
// conversation, asks the three feedback questions in pi, and saves the restricted submission.
// When the upload mode asks for it, it then asks one upload question in pi, and offers browser
// login if this computer isn't connected to an account yet.
// Usage: `/fbn-session-analysis` (default save), `/fbn-session-analysis no-save` (preview only),
// or `/fbn-session-analysis /absolute/directory` (save in that directory).
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { spawn, type ChildProcess } from "node:child_process";
import { randomUUID } from "node:crypto";
import { existsSync } from "node:fs";
import { dirname, isAbsolute, join, resolve } from "node:path";
import { createInterface } from "node:readline";
import { fileURLToPath } from "node:url";

const CHECKOUT = resolve(dirname(fileURLToPath(import.meta.url)), "..", "..");
// FBN_SESSION_ANALYSIS_LAUNCHER can point at an extracted portable bundle's scripts/fbn_session_analysis.py.
const LAUNCHER =
  process.env.FBN_SESSION_ANALYSIS_LAUNCHER ||
  join(CHECKOUT, "fbn", "session_analysis", "skill", "scripts", "fbn_session_analysis.py");
const PYTHON = process.env.FBN_PYTHON || (process.platform === "win32" ? "python" : "python3");
const UPLOADER = join(dirname(LAUNCHER), "fbn_upload.py");
const STATUS_KEY = "fbn-session-analysis";
const UPLOAD_QUESTIONS = new Set(["awaiting_decision", "setup_required"]);
const NOT_CONNECTED = new Set(["setup_incomplete", "unauthorized"]);
const CONNECTED = new Set(["connected", "already_connected"]);

type Question = { field: string; question: string; answers: unknown[]; scale?: string };
type Result = Record<string, any>;
type UploadQuestion = { field: string; question: string; detail?: string; answers: { value: string; label: string }[] };

function validUploadQuestion(question: unknown): question is UploadQuestion {
  const value = question as UploadQuestion;
  return !!value && typeof value.field === "string" && typeof value.question === "string"
    && Array.isArray(value.answers) && value.answers.length > 1
    && value.answers.every((answer) => typeof answer?.value === "string" && typeof answer?.label === "string");
}

export function uploadLine(upload: Result | undefined, savedFile?: string): string | undefined {
  if (!upload || typeof upload.status !== "string") return undefined;
  // The full path also works for a copy that pi installed, outside any checkout.
  const command = `${PYTHON} "${UPLOADER}"`;
  const retry = upload.retry && savedFile && upload.file === savedFile
    && typeof upload.fingerprint === "string" && /^[a-f0-9]{64}$/.test(upload.fingerprint)
    ? ` To retry the same report, replace FILE with the quoted saved path in \`${command} retry FILE --fingerprint ${upload.fingerprint}\`.` : "";
  const historyWarning = upload.history_status === "not_recorded"
    ? " Local upload history could not be recorded; preserve the receipt and saved report." + retry : "";
  if (upload.confirmation === "unconfirmed") return `Upload unconfirmed (${upload.status}).${retry}`;
  if (upload.status === "upload_history_permission_denied") return `Not sent: local upload history is not writable.${retry}`;
  switch (upload.status) {
    case "uploaded": return `Uploaded to FBN (receipt ${upload.receipt_id ?? "recorded"}).${historyWarning}`;
    case "duplicate": return "Already uploaded to FBN." + historyWarning;
    case "declined": return "Not uploaded: you chose not to upload this report.";
    case "off": return upload.mode === "never" ? "Uploads are off (mode: never)." : undefined;
    case "not_saved": return undefined;
    case "upload_mode_changed": return "Not uploaded. The upload setting changed. Review your settings and the report again.";
    case "submission_changed": return "Not uploaded. The saved report changed. Review it again before sharing.";
    case "invalid_upload_question": return "Not uploaded. The upload question was incomplete. Review the report again.";
    case "no_answer": return "Not uploaded: the upload question was dismissed.";
    case "setup_incomplete":
    case "unauthorized":
      return `Not uploaded: this computer isn't connected to your FBN account. Run \`${command} login\` in your own terminal to connect it in the browser (never paste a key into a chat).${retry}`;
    case "login_not_finished": return `Not uploaded: ${upload.message ?? "the login didn't finish."}`;
    case "rejected": return `Not uploaded: the service rejected the report (${upload.rejection_code ?? "invalid"}).`;
    default: return `Not uploaded (${upload.status}).${retry}`;
  }
}

function answerLabel(value: unknown, question: Question): string {
  if (value === null) return "Skip this question";
  if (value === true) return "Yes";
  if (value === false) return "No";
  if (typeof value === "number" && question.scale) {
    if (value === 1) return "1 – did not work";
    if (value === 5) return "5 – fully worked";
  }
  const text = String(value);
  return text.charAt(0).toUpperCase() + text.slice(1);
}

function previewLines(submission: Result | undefined): string[] {
  if (!submission) return [];
  const classification = submission.analytics?.classification ?? {};
  const outcomes = submission.analytics?.outcomes ?? {};
  const usage = submission.work_usage ?? {};
  const tokens =
    typeof usage.total_tokens === "number"
      ? `${usage.total_tokens.toLocaleString("en-US")}${usage.partial ? " (partial)" : ""}`
      : "unavailable";
  return [
    `Category: ${classification.primary_category ?? "unknown"} · difficulty: ${classification.difficulty ?? "unknown"}`,
    `Acceptance: ${outcomes.acceptance?.label ?? "unknown"} · satisfaction: ${outcomes.satisfaction?.label ?? "unknown"} · success: ${outcomes.task_success?.label ?? "unknown"}`,
    `Work turns: ${submission.timing?.work_turns ?? "unknown"} · work tokens: ${tokens}`,
  ];
}

export default function (pi: ExtensionAPI) {
  let running: ChildProcess | undefined;

  // Runs one upload command, which prints JSON lines, and returns the last one.
  async function runUploader(args: string[], onLine?: (line: Result) => void): Promise<Result> {
    if (!existsSync(UPLOADER)) return { status: "upload_launcher_missing" };
    const child = spawn(PYTHON, ["-B", UPLOADER, ...args],
      { cwd: dirname(UPLOADER), stdio: ["ignore", "pipe", "ignore"], env: process.env });
    running = child;
    let last: Result = { status: "upload_command_failed" };
    try {
      const lines = createInterface({ input: child.stdout! });
      for await (const line of lines) {
        try {
          last = JSON.parse(line);
        } catch {
          continue;
        }
        onLine?.(last);
      }
      await new Promise<void>((done) => {
        if (child.exitCode !== null || child.signalCode !== null) done();
        else child.once("close", () => done());
      });
    } finally {
      running = undefined;
    }
    return last;
  }

  // Applies one explicit answer through the shared Python state machine and returns the next block.
  function decideUpload(file: string, field: string, value: string, fingerprint: string): Promise<Result> {
    return runUploader(["decide", "--file", file, "--field", field, "--value", value, "--fingerprint", fingerprint]);
  }

  pi.on("session_shutdown", async () => {
    running?.kill();
  });

  pi.registerCommand("fbn-session-analysis", {
    description: "Summarise this conversation's completed turns with FBN and collect your feedback",
    handler: async (args, ctx) => {
      if (running) {
        ctx.ui.notify("FBN: an analysis is already running in this pi process.", "warning");
        return;
      }
      if (!ctx.hasUI) {
        ctx.ui.notify("FBN: this command needs pi's interactive or RPC mode to ask the feedback questions.", "error");
        return;
      }
      const option = (args ?? "").trim();
      const saveArgs: string[] = [];
      if (option === "no-save") {
        saveArgs.push("--no-save-submission");
      } else if (option) {
        if (!isAbsolute(option)) {
          ctx.ui.notify("FBN: give an absolute directory, `no-save`, or nothing for the default folder.", "error");
          return;
        }
        saveArgs.push("--save-submission", join(option, `pi-session-${randomUUID().replace(/-/g, "").slice(0, 12)}.json`));
      }
      if (!existsSync(LAUNCHER)) {
        ctx.ui.notify("FBN: the session-analysis launcher was not found. Set FBN_SESSION_ANALYSIS_LAUNCHER.", "error");
        return;
      }

      // Only turns that finished before this command are analysed.
      await ctx.waitForIdle();
      const cutoff = new Date().toISOString();
      const sessionFile = ctx.sessionManager.getSessionFile();
      if (!sessionFile || !existsSync(sessionFile)) {
        ctx.ui.notify("FBN: this conversation has no saved session file yet (or pi was started with --no-session).", "error");
        return;
      }

      const child = spawn(
        PYTHON,
        ["-B", LAUNCHER, "--mode", "in-session", "--source-harness", "pi", "--session-file", sessionFile,
          "--cutoff-at", cutoff, "--feedback-stdin", "--session-name", "pi-session", ...saveArgs],
        { cwd: dirname(LAUNCHER), stdio: ["pipe", "pipe", "ignore"], env: process.env },
      );
      running = child;
      ctx.ui.setStatus(STATUS_KEY, "FBN: analysing completed turns…");
      let final: Result | undefined;
      let failure: string | undefined;
      const exited = new Promise<void>((done) => {
        child.once("close", () => done());
        child.once("error", () => {
          failure = "launch_failed";
          done();
        });
      });

      try {
        const lines = createInterface({ input: child.stdout! });
        for await (const line of lines) {
          let message: Result;
          try {
            message = JSON.parse(line);
          } catch {
            continue;
          }
          if (message.status !== "feedback_required") {
            final = message;
            continue;
          }
          ctx.ui.setStatus(STATUS_KEY, "FBN: waiting for your feedback");
          ctx.ui.setWidget(STATUS_KEY, [
            "FBN preview (restricted). The questions are about the original work:",
            ...previewLines(message.submission),
          ]);
          const answers: Record<string, unknown> = {};
          let dismissed = false;
          const questions: Question[] = Array.isArray(message.questions) ? message.questions : [];
          for (const [index, question] of questions.entries()) {
            const labels = question.answers.map((value) => answerLabel(value, question));
            const choice = await ctx.ui.select(`${index + 1}/${questions.length} ${question.question}`, labels);
            if (choice === undefined) {
              dismissed = true;
              break;
            }
            answers[question.field] = question.answers[labels.indexOf(choice)];
          }
          ctx.ui.setWidget(STATUS_KEY, undefined);
          ctx.ui.setStatus(STATUS_KEY, "FBN: finishing…");
          if (dismissed) {
            // No answer is not consent to skip: closing input leaves the run unpublished.
            child.stdin?.end();
          } else {
            child.stdin?.write(JSON.stringify(answers) + "\n");
          }
        }
        await exited;
      } finally {
        running = undefined;
        ctx.ui.setStatus(STATUS_KEY, undefined);
        ctx.ui.setWidget(STATUS_KEY, undefined);
      }

      if (!final) {
        ctx.ui.notify(`FBN: the analysis ended without a result${failure ? ` (${failure})` : ""}.`, "error");
        return;
      }
      if (final.status !== "complete") {
        const deferred = final.status === "deferred";
        const reason = final.error_code === "feedback_required"
          ? "feedback was dismissed, so nothing was saved"
          : final.error_code ?? "unknown_error";
        ctx.ui.notify(`FBN: ${final.status} — ${reason}.`, deferred ? "warning" : "error");
        return;
      }
      const saved = final.saved_submission ? `Saved: ${final.saved_submission}` : "Preview only; nothing was saved.";
      let upload: Result | undefined = final.upload;
      const fingerprint = upload?.fingerprint;
      if (upload && (UPLOAD_QUESTIONS.has(upload.status) || NOT_CONNECTED.has(upload.status))
          && (typeof fingerprint !== "string" || !/^[a-f0-9]{64}$/.test(fingerprint))) {
        upload = { status: "invalid_upload_question" };
      }
      // Ask at most the mode question and then the share question; dismissal sends nothing.
      for (let step = 0; step < 3 && upload && UPLOAD_QUESTIONS.has(upload.status); step++) {
        const question = upload.question;
        if (!validUploadQuestion(question) || typeof upload.file !== "string" || upload.fingerprint !== fingerprint) {
          upload = { status: "invalid_upload_question" };
          break;
        }
        const labels = question.answers.map((answer) => answer.label);
        if (question.detail) ctx.ui.setWidget(STATUS_KEY, [question.detail]);
        const choice = await ctx.ui.select(question.question, labels);
        ctx.ui.setWidget(STATUS_KEY, undefined);
        if (choice === undefined || !labels.includes(choice)) {
          upload = { status: "no_answer" };
          break;
        }
        ctx.ui.setStatus(STATUS_KEY, "FBN: applying your upload choice…");
        upload = await decideUpload(upload.file, question.field, question.answers[labels.indexOf(choice)].value, fingerprint);
        ctx.ui.setStatus(STATUS_KEY, undefined);
      }
      // The person chose to upload, but this computer isn't connected to their account.
      if (upload && NOT_CONNECTED.has(upload.status) && upload.fingerprint === fingerprint && typeof final.saved_submission === "string") {
        const connect = "Connect in the browser";
        const choice = await ctx.ui.select("Connect your FBN account to upload this report?", [connect, "Not now"]);
        if (choice === connect) {
          ctx.ui.setStatus(STATUS_KEY, "FBN: waiting for you to approve in the browser…");
          const login = await runUploader(["login", "--json"], (line) => {
            if (line.status === "waiting" && typeof line.url === "string") {
              ctx.ui.setWidget(STATUS_KEY, ["If no page opened, open this address on this computer:", line.url]);
            }
          });
          ctx.ui.setWidget(STATUS_KEY, undefined);
          upload = CONNECTED.has(login.status)
            ? await runUploader(["retry", final.saved_submission, "--fingerprint", fingerprint])
            : { status: "login_not_finished", message: login.message };
          ctx.ui.setStatus(STATUS_KEY, undefined);
        }
      }
      // Never offer recovery using a replacement fingerprint returned after a question.
      const uploaded = uploadLine(upload, upload?.fingerprint === fingerprint ? final.saved_submission : undefined);
      ctx.ui.notify(["FBN analysis complete.", ...previewLines(final.submission), saved,
        ...(uploaded ? [uploaded] : [])].join("\n"), "info");
    },
  });
}
