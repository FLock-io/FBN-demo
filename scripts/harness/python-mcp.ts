// ## Glossary
// FBN: FLock Benchmark Network. MCP: Model Context Protocol, the host tool/form transport.
// Backend: the existing Python server. Standard input/output: private process streams.
// Process group: the launched backend and its owned children. EOF: end of input.
// TypeScript: typed JavaScript executed by Node's built-in type stripping.
import { execFile, spawn, type ChildProcessWithoutNullStreams } from "node:child_process";
import { existsSync } from "node:fs";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

export type PythonLaunch = { python: string; args: string[]; cwd: string };
type ProcessIdentity = { pid: number; parent: number; group: number; started: string };

async function processTable(): Promise<ProcessIdentity[]> {
  if (process.platform === "win32") return [];
  return new Promise(resolve => {
    // Numeric ownership and start times only: no process arguments, paths or content.
    try { execFile("ps", ["-axo", "pid=,ppid=,pgid=,stat=,lstart="],
      { timeout: 1000, maxBuffer: 4 * 1024 * 1024 }, (error, output) => {
        if (error) { resolve([]); return; }
        const rows: ProcessIdentity[] = [];
        for (const line of output.split("\n")) {
          const match = /^\s*(\d+)\s+(\d+)\s+(\d+)\s+(\S+)\s+(.+?)\s*$/.exec(line);
          if (match && !match[4].startsWith("Z")) rows.push({
            pid: Number(match[1]), parent: Number(match[2]), group: Number(match[3]),
            started: match[5].replace(/\s+/g, " "),
          });
        }
        resolve(rows);
      }); } catch { resolve([]); }
  });
}

export function pythonLaunch(entryUrl: string, moduleName: string, args: string[] = process.argv.slice(2)): PythonLaunch {
  const root = resolve(dirname(fileURLToPath(entryUrl)), "..", "..");
  const cwd = existsSync(join(root, "fbn", "__init__.py")) ? root : join(root, "scripts");
  if (!existsSync(join(cwd, "fbn", "__init__.py"))) throw new Error("runtime_unavailable");
  let python = process.env.FBN_PYTHON || "python3";
  const pythonArgs: string[] = [];
  for (let index = 0; index < args.length; index += 1) {
    const option = args[index];
    if (option === "--python") {
      python = args[++index];
      if (!python || python.includes("\0")) throw new Error("invalid_launcher_arguments");
    } else if (option.startsWith("--python-arg=")) {
      pythonArgs.push(option.slice("--python-arg=".length));
    } else if (option === "--python-arg") {
      const value = args[++index];
      if (value === undefined) throw new Error("invalid_launcher_arguments");
      pythonArgs.push(value);
    } else {
      throw new Error("invalid_launcher_arguments");
    }
  }
  if (!python || pythonArgs.some(value => value.includes("\0"))) throw new Error("invalid_launcher_arguments");
  // Overrides belong to trusted host registration/test startup, never model tool arguments.
  return { python, args: pythonArgs.length ? pythonArgs : ["-B", "-m", moduleName], cwd };
}

export function runPythonMcp(entryUrl: string, moduleName: string): void {
  let launch: PythonLaunch;
  try {
    launch = pythonLaunch(entryUrl, moduleName);
  } catch {
    process.stderr.write("FBN: launcher_configuration_failed\n");
    process.exitCode = 2;
    return;
  }
  let child: ChildProcessWithoutNullStreams;
  try {
    child = spawn(launch.python, launch.args, {
      cwd: launch.cwd, env: { ...process.env, PYTHONDONTWRITEBYTECODE: "1" },
      stdio: ["pipe", "pipe", "pipe"], detached: process.platform !== "win32",
    });
  } catch {
    process.stderr.write("FBN: python_backend_unavailable\n");
    process.exitCode = 1;
    return;
  }
  let closed = false;
  let stopping = false;
  let signalCode: number | undefined;
  let spawnFailed = false;
  const timers: NodeJS.Timeout[] = [];
  const owned = new Map<number, ProcessIdentity>();
  let inspectionUnavailable = false;
  let cleanupNotice = false;
  const captureOwned = async (): Promise<void> => {
    if (!child.pid || closed || child.exitCode !== null || child.signalCode !== null) return;
    const rows = await processTable();
    if (!rows.length) inspectionUnavailable = true;
    if (closed || child.exitCode !== null || child.signalCode !== null) return;
    const descendants = new Set([child.pid]);
    let changed = true;
    while (changed) {
      changed = false;
      for (const row of rows) if (descendants.has(row.parent) && !descendants.has(row.pid)) {
        descendants.add(row.pid);
        changed = true;
      }
    }
    for (const row of rows) if (descendants.has(row.pid)) owned.set(row.pid, row);
  };
  const signalOwned = async (signal: NodeJS.Signals): Promise<number> => {
    if (!owned.size) return 0;
    const current = await processTable();
    if (!current.length) inspectionUnavailable = true;
    const groups = new Set<number>();
    for (const row of current) {
      const original = owned.get(row.pid);
      // Revalidate identity before acting; a reused PID is not our process.
      if (original?.started === row.started && original.group === row.group) groups.add(row.group);
    }
    for (const group of groups) {
      try { process.kill(-group, signal); } catch { /* Already stopped. */ }
    }
    return groups.size;
  };
  const forceStop = async (signal: NodeJS.Signals): Promise<void> => {
    await captureOwned();
    await signalOwned(signal);
    if (inspectionUnavailable && !cleanupNotice) {
      cleanupNotice = true;
      process.stderr.write("FBN: forced_process_inspection_unavailable\n");
    }
    killGroup(signal);
  };
  const killGroup = (signal: NodeJS.Signals): void => {
    if (closed || !child.pid) return;
    try {
      if (process.platform === "win32") child.kill(signal);
      else process.kill(-child.pid, signal);
    } catch { /* An already-exited child needs no further action. */ }
  };
  const stop = (): void => {
    if (closed || stopping) return;
    stopping = true;
    // Capture separately grouped evaluators before EOF can reparent them.
    // EOF then lets the backend cancel its controller and drain final messages.
    process.stdin.unpipe(child.stdin);
    void captureOwned().finally(() => { if (!closed) child.stdin.end(); });
    timers.push(setTimeout(() => { void forceStop("SIGTERM"); }, 5000));
    timers.push(setTimeout(() => { void forceStop("SIGKILL"); }, 8000));
    for (const timer of timers) timer.unref();
  };
  const interrupt = (): void => { signalCode = 130; stop(); };
  const terminate = (): void => { signalCode = 143; stop(); };
  process.on("SIGINT", interrupt);
  process.on("SIGTERM", terminate);
  process.stdin.on("end", stop);
  process.stdin.on("error", stop);
  process.stdout.on("error", stop);
  child.stdin.on("error", stop);
  // Only protocol bytes reach stdout; provider/backend diagnostics remain private.
  child.stderr.resume();
  child.stdout.pipe(process.stdout, { end: false });
  process.stdin.pipe(child.stdin, { end: false });
  child.once("error", () => {
    spawnFailed = true;
    process.stderr.write("FBN: python_backend_unavailable\n");
  });
  child.once("close", async (code, signal) => {
    closed = true;
    for (const timer of timers) clearTimeout(timer);
    process.stdin.unpipe(child.stdin);
    process.stdin.pause();
    process.removeListener("SIGINT", interrupt);
    process.removeListener("SIGTERM", terminate);
    process.stdin.removeListener("end", stop);
    process.stdin.removeListener("error", stop);
    process.stdout.removeListener("error", stop);
    // A backend can exit before cleaning its separately grouped evaluator.
    // Only identities observed under this backend are eligible for cleanup.
    if (stopping && await signalOwned("SIGTERM")) {
      await new Promise(resolve => setTimeout(resolve, 1000));
      await signalOwned("SIGKILL");
    }
    process.exitCode = signalCode ?? (spawnFailed ? 1 : code ?? (signal ? 1 : 0));
  });
}
