// ## Glossary
// FBN: FLock Benchmark Network. pi: the coding-agent harness that loads this extension.
// Session file: pi's saved record of this conversation. Cutoff: the instant this command starts;
// later activity is excluded. Restricted submission: the validated FBN record without
// conversation text, quotes, identities or exact timestamps. Evaluator: the pinned Codex model
// that FBN runs separately; pi's own model is never used for the analysis.
//
// Adds `/fbn-session-analysis` to pi. The command summarises the completed turns of the current
// conversation, asks the three feedback questions in pi, and saves the restricted submission.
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
const PYTHON = process.env.FBN_PYTHON || "python3";
const STATUS_KEY = "fbn-session-analysis";

type Question = { field: string; question: string; answers: unknown[]; scale?: string };
type Result = Record<string, any>;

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
      ctx.ui.notify(["FBN analysis complete.", ...previewLines(final.submission), saved].join("\n"), "info");
    },
  });
}
