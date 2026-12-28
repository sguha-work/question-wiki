import { useEffect, useRef, useState } from "react";

const POLL_SECONDS = 5;

const DIRECT_STEPS = [
  {
    title: "Send the question",
    detail: "POST /api/question with direct set to true.",
  },
  {
    title: "Read this response",
    detail: "The answer, model, cost, and tokens come back in the same call.",
  },
];

const QUEUED_STEPS = [
  {
    title: "Queue the question",
    detail: "POST /api/question with direct set to false. The API returns a pool id.",
  },
  {
    title: "Check status every 5 seconds",
    detail: "GET /api/pool/{pool id} until status is COMPLETED.",
  },
  {
    title: "Load the stored answer",
    detail: "GET /api/answer/by_question_d/{question id}, then show it here.",
  },
];

export default function App() {
  const [question, setQuestion] = useState("");
  const [direct, setDirect] = useState(false);
  const [phase, setPhase] = useState("idle");
  const [formError, setFormError] = useState("");
  const [error, setError] = useState("");
  const [meta, setMeta] = useState(null);
  const [polls, setPolls] = useState([]);
  const [poolStatus, setPoolStatus] = useState(null);
  const [secondsLeft, setSecondsLeft] = useState(null);
  const [result, setResult] = useState(null);
  const [step, setStep] = useState(-1);

  const pollRef = useRef(null);
  const runRef = useRef(0);
  const busyRef = useRef(false);

  function clearPoll() {
    if (pollRef.current) {
      clearInterval(pollRef.current);
      pollRef.current = null;
    }
  }

  useEffect(() => {
    return () => {
      runRef.current += 1;
      clearPoll();
    };
  }, []);

  const busy = phase === "submitting" || phase === "polling" || phase === "fetching";
  const viewMode = meta?.mode ?? (direct ? "direct" : "queued");
  const steps = viewMode === "direct" ? DIRECT_STEPS : QUEUED_STEPS;

  async function onSubmit(event) {
    event.preventDefault();
    if (busyRef.current) return;

    const questionText = question.trim();
    if (!questionText) {
      setFormError("Enter a question before submitting.");
      document.getElementById("question")?.focus();
      return;
    }

    const myRun = runRef.current + 1;
    runRef.current = myRun;
    busyRef.current = true;
    clearPoll();
    setFormError("");
    setError("");
    setResult(null);
    setPolls([]);
    setPoolStatus(null);
    setSecondsLeft(null);
    setMeta(null);
    setStep(0);
    setPhase("submitting");

    try {
      const res = await fetch("/api/question", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question: questionText, direct }),
      });
      const data = await parseBody(res);
      if (runRef.current !== myRun) return;

      if (!res.ok) {
        fail(0, messageFrom(data, res.status));
        return;
      }

      if (direct) {
        setMeta({
          mode: "direct",
          question: data?.question ?? questionText,
          questionId: data?.question_id ?? null,
          poolId: null,
          askedOn: data?.question_asked_on ?? null,
        });
        setResult(normalizeResult(data));
        setStep(2);
        setPhase("done");
        busyRef.current = false;
        return;
      }

      if (data?.pool_id == null || data?.question_id == null) {
        fail(0, "The API accepted the question but did not return a pool id and question id.");
        return;
      }

      setMeta({
        mode: "queued",
        question: data.question ?? questionText,
        questionId: data.question_id,
        poolId: data.pool_id,
        askedOn: data.question_asked_on ?? null,
      });
      setPoolStatus("PENDING");
      setSecondsLeft(POLL_SECONDS);
      setStep(1);
      setPhase("polling");
      startPolling(myRun, data.pool_id, data.question_id);
    } catch (err) {
      if (runRef.current !== myRun) return;
      fail(0, err?.message || "The question could not be sent.");
    }
  }

  function startPolling(myRun, poolId, questionId) {
    clearPoll();
    let left = POLL_SECONDS;
    let inFlight = false;
    let stopped = false;

    pollRef.current = setInterval(() => {
      if (stopped || runRef.current !== myRun) {
        clearPoll();
        return;
      }
      left -= 1;
      if (left > 0) {
        setSecondsLeft(left);
        return;
      }
      left = POLL_SECONDS;
      setSecondsLeft(POLL_SECONDS);
      if (inFlight) return;
      inFlight = true;
      checkStatus().finally(() => {
        inFlight = false;
      });
    }, 1000);

    async function checkStatus() {
      if (stopped || runRef.current !== myRun) return;
      const at = new Date().toISOString();
      try {
        const res = await fetch(`/api/pool/${poolId}`);
        const data = await parseBody(res);
        if (stopped || runRef.current !== myRun) return;

        if (res.status === 404) {
          stopped = true;
          clearPoll();
          pushPoll(at, "NOT FOUND", `GET /api/pool/${poolId} returned 404.`);
          fail(1, "This pool id was not found, so status checks have stopped.");
          return;
        }

        if (!res.ok) {
          pushPoll(at, "ERROR", messageFrom(data, res.status));
          return;
        }

        const status = data?.status ?? "UNKNOWN";
        setPoolStatus(status);
        pushPoll(at, status, `GET /api/pool/${poolId}`);

        if (String(status).toUpperCase() === "COMPLETED") {
          stopped = true;
          clearPoll();
          setSecondsLeft(null);
          await loadAnswer(myRun, data?.question_id ?? questionId);
        }
      } catch (err) {
        if (stopped || runRef.current !== myRun) return;
        pushPoll(at, "ERROR", err?.message || "The status check could not reach the API.");
      }
    }
  }

  async function loadAnswer(myRun, questionId) {
    setStep(2);
    setPhase("fetching");
    try {
      const res = await fetch(`/api/answer/by_question_d/${questionId}`);
      const data = await parseBody(res);
      if (runRef.current !== myRun) return;
      if (!res.ok) {
        fail(2, messageFrom(data, res.status));
        return;
      }
      setResult(normalizeResult(data));
      setStep(3);
      setPhase("done");
      busyRef.current = false;
    } catch (err) {
      if (runRef.current !== myRun) return;
      fail(2, err?.message || "The answer could not be loaded.");
    }
  }

  function stopChecking() {
    runRef.current += 1;
    clearPoll();
    busyRef.current = false;
    setSecondsLeft(null);
    setPhase("stopped");
  }

  function fail(atStep, text) {
    clearPoll();
    busyRef.current = false;
    setSecondsLeft(null);
    setStep(atStep);
    setError(text);
    setPhase("error");
  }

  function pushPoll(at, status, detail) {
    setPolls((prev) => [...prev, { at, status, detail }].slice(-50));
  }

  const sentence = statusSentence({
    phase,
    direct,
    error,
    secondsLeft,
    meta,
  });
  const visiblePolls = polls.slice(-8);
  const askedQuestion = result?.question || meta?.question || "";

  return (
    <div className="shell">
      <header className="hero">
        <p className="eyebrow">Question Wiki</p>
        <h1>Submit a question and follow the path that answers it.</h1>
        <p className="lede">
          Check <strong>Direct</strong> for one request that returns the model
          answer immediately. Leave it unchecked to queue the question: this page
          checks the job every 5 seconds and, when the status is{" "}
          <strong>COMPLETED</strong>, loads the stored answer. Each submit stands
          alone. Earlier questions are not sent as context.
        </p>
      </header>

      <div className="layout">
        <section className="card" aria-labelledby="ask-heading">
          <div className="card-head">
            <h2 id="ask-heading">Question</h2>
            <p>The checkbox is applied on the next submit.</p>
          </div>

          <form onSubmit={onSubmit} noValidate>
            <label htmlFor="question">Your question</label>
            <textarea
              id="question"
              name="question"
              rows={6}
              value={question}
              placeholder="What is photosynthesis?"
              disabled={busy}
              onChange={(event) => {
                setQuestion(event.target.value);
                if (formError) setFormError("");
              }}
              onKeyDown={(event) => {
                if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
                  event.preventDefault();
                  if (!busy) event.currentTarget.form?.requestSubmit();
                }
              }}
            />
            {formError ? <p className="field-error">{formError}</p> : null}
            <p className="field-hint">Ctrl+Enter submits. Enter adds a new line.</p>

            <label className="check">
              <input
                type="checkbox"
                name="direct"
                checked={direct}
                disabled={busy}
                aria-describedby="mode-explanation"
                onChange={(event) => setDirect(event.target.checked)}
              />
              <span>
                <strong>Direct</strong>
                <span className="hint">
                  Answer in this request. Leave unchecked to queue the question
                  and poll for the result.
                </span>
              </span>
            </label>

            <div
              id="mode-explanation"
              className="mode-card"
              data-mode={direct ? "direct" : "queued"}
            >
              {direct ? (
                <>
                  <p className="mode-kicker">Direct is on</p>
                  <p>
                    Submit sends <code>POST /api/question</code> with{" "}
                    <code>direct: true</code>. The API calls the model in that
                    request and does not offer the Wikipedia tool. Output is filled
                    from this response: answer text, model name, total cost, and
                    total tokens.
                  </p>
                </>
              ) : (
                <>
                  <p className="mode-kicker">Direct is off</p>
                  <p>
                    Submit sends <code>POST /api/question</code> with{" "}
                    <code>direct: false</code>. The API stores the question, starts
                    a background worker, and returns a pool id. The worker can
                    fetch Wikipedia context, write the answer, and set the pool
                    status to <code>COMPLETED</code>.
                  </p>
                  <p>
                    This page waits 5 seconds, then calls{" "}
                    <code>GET /api/pool/{"{pool id}"}</code> every 5 seconds. When
                    the status is <code>COMPLETED</code>, it calls{" "}
                    <code>GET /api/answer/by_question_d/{"{question id}"}</code> and
                    shows that answer here.
                  </p>
                </>
              )}
            </div>

            <button type="submit" className="primary" disabled={busy}>
              {phase === "submitting"
                ? "Sending question…"
                : phase === "polling"
                  ? "Checking status…"
                  : phase === "fetching"
                    ? "Loading answer…"
                    : "Submit question"}
            </button>
          </form>
        </section>

        <section className="card output-card" aria-labelledby="output-heading">
          <div className="card-head">
            <div>
              <h2 id="output-heading">Output</h2>
              <p>Answer text, model, total cost, and total tokens.</p>
            </div>
            <span className={`badge ${viewMode}`}>
              {meta
                ? viewMode === "direct"
                  ? "Direct call"
                  : "Queued job"
                : viewMode === "direct"
                  ? "Next submit · Direct"
                  : "Next submit · Queued"}
            </span>
          </div>

          <p className={phase === "error" ? "status is-error" : "status"} role="status">
            {sentence}
          </p>

          <ol className="steps">
            {steps.map((item, index) => {
              const marker = stepMarker(index, step, phase);
              return (
                <li key={item.title} className={marker}>
                  <div className="rail" aria-hidden="true">
                    <span className="dot" />
                    <span className="line" />
                  </div>
                  <div>
                    <strong>{item.title}</strong>
                    <p>{item.detail}</p>
                  </div>
                </li>
              );
            })}
          </ol>

          {meta?.mode === "queued" ? (
            <div className="poll-box">
              <div className="poll-top">
                <div>
                  <p className="poll-ids">
                    Question {meta.questionId} · Pool {meta.poolId}
                    {poolStatus ? ` · ${poolStatus}` : ""}
                  </p>
                  <p className="poll-count">
                    {polls.length === 0
                      ? "No status check yet."
                      : `${polls.length} status ${polls.length === 1 ? "check" : "checks"} so far.`}
                    {polls.length > visiblePolls.length
                      ? ` Showing the latest ${visiblePolls.length}.`
                      : ""}
                  </p>
                </div>
                {phase === "polling" ? (
                  <div className="countdown" aria-hidden="true">
                    <span className="count">{secondsLeft}</span>
                    <span>sec</span>
                  </div>
                ) : null}
              </div>

              {visiblePolls.length > 0 ? (
                <ul className="log">
                  {visiblePolls.map((entry, index) => (
                    <li key={`${entry.at}-${index}`}>
                      <time dateTime={entry.at}>{formatTime(entry.at)}</time>
                      <span className={`pill ${statusTone(entry.status)}`}>{entry.status}</span>
                      <span>{entry.detail}</span>
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="quiet">
                  The first check runs 5 seconds after the question is accepted,
                  then again every 5 seconds while the status stays pending.
                </p>
              )}

              {phase === "polling" ? (
                <button type="button" className="ghost" onClick={stopChecking}>
                  Stop checking
                </button>
              ) : null}
              {phase === "polling" ? (
                <p className="fine">
                  Stopping only ends requests from this page. The server job keeps
                  running. If the model key or connection fails, the status can
                  stay <code>PENDING</code>, and checking continues until you stop
                  it or the status becomes <code>COMPLETED</code>.
                </p>
              ) : null}
            </div>
          ) : null}

          <div className="answer-block">
            <h3>Answer</h3>
            {askedQuestion ? <p className="asked">{askedQuestion}</p> : null}
            {result ? (
              result.answer ? (
                <div className="answer-text">{result.answer}</div>
              ) : (
                <p className="empty-answer">
                  The response did not include answer text. The question was still
                  stored. On a direct call this usually means the model key was
                  rejected or the model connection failed. Model, cost, and tokens
                  below are shown as the API reported them.
                </p>
              )
            ) : (
              <p className="placeholder">
                {phase === "polling"
                  ? "The answer is loaded only after a status check returns COMPLETED."
                  : phase === "fetching"
                    ? "Status is COMPLETED. The answer request is in progress."
                    : "The answer text from the API will appear here."}
              </p>
            )}
          </div>

          <dl className="metrics">
            <div>
              <dt>Model</dt>
              <dd>{result ? displayValue(result.model) : "—"}</dd>
            </div>
            <div>
              <dt>Total cost</dt>
              <dd>{result ? formatNumber(result.cost) : "—"}</dd>
            </div>
            <div>
              <dt>Total tokens</dt>
              <dd>{result ? formatNumber(result.tokens?.total_tokens) : "—"}</dd>
            </div>
          </dl>

          {result?.tokens &&
          (result.tokens.prompt_tokens != null ||
            result.tokens.completion_tokens != null) ? (
            <p className="token-split">
              Prompt {formatNumber(result.tokens.prompt_tokens)}
              <span aria-hidden="true"> · </span>
              Completion {formatNumber(result.tokens.completion_tokens)}
            </p>
          ) : null}

          {result ? (
            <p className="meta-line">
              {[
                result.askedOn ? `Asked ${formatWhen(result.askedOn)}` : null,
                result.answeredOn ? `Answered ${formatWhen(result.answeredOn)}` : null,
                result.questionId != null ? `Question ${result.questionId}` : null,
                result.answerId ? `Answer ${result.answerId}` : null,
              ]
                .filter(Boolean)
                .join(" · ")}
            </p>
          ) : null}
        </section>
      </div>

      <section className="paths" aria-labelledby="how-heading">
        <h2 id="how-heading">How a submit works</h2>
        <div className="path-grid">
          <article className="path" data-mode="direct">
            <h3>Direct call</h3>
            <p>Use this when you want the model’s own answer, in this request.</p>
            <ol>
              <li>Check Direct, then submit.</li>
              <li>
                The page posts the question to <code>/api/question</code> with{" "}
                <code>direct</code> true.
              </li>
              <li>
                The API stores the question and asks the model to write the answer.
                The Wikipedia tool is not offered on this path.
              </li>
              <li>
                Output shows <code>answer</code>, <code>answer_by_model</code>,{" "}
                <code>answer_cost</code>, and <code>answer_token.total_tokens</code>.
              </li>
            </ol>
          </article>
          <article className="path" data-mode="queued">
            <h3>Queued job</h3>
            <p>Use this when the answer should be grounded in Wikipedia.</p>
            <ol>
              <li>Leave Direct unchecked, then submit.</li>
              <li>
                The page posts the question with <code>direct</code> false. The API
                returns <code>question_id</code> and <code>pool_id</code> while a
                background worker runs.
              </li>
              <li>
                The worker lets the model request Wikipedia keywords, loads page
                summaries, and writes the answer from that context. It stores the
                answer, then marks the pool <code>COMPLETED</code>.
              </li>
              <li>
                Starting 5 seconds after that response, this page polls{" "}
                <code>/api/pool/{"{pool id}"}</code> every 5 seconds.
              </li>
              <li>
                On <code>COMPLETED</code>, it calls{" "}
                <code>/api/answer/by_question_d/{"{question id}"}</code> and shows
                the same four output fields.
              </li>
            </ol>
          </article>
        </div>
      </section>
    </div>
  );
}

function statusSentence({ phase, direct, error, secondsLeft, meta }) {
  if (phase === "submitting") {
    return direct
      ? "Sending POST /api/question with direct set to true."
      : "Sending POST /api/question with direct set to false.";
  }
  if (phase === "polling") {
    const wait = secondsLeft == null ? POLL_SECONDS : secondsLeft;
    return `Question ${meta?.questionId ?? ""} is queued in pool ${meta?.poolId ?? ""}. Next status check in ${wait} seconds.`;
  }
  if (phase === "fetching") {
    return `Pool status is COMPLETED. Loading GET /api/answer/by_question_d/${meta?.questionId}.`;
  }
  if (phase === "done" && meta?.mode === "direct") {
    return "Direct response received. The answer, model, cost, and token total below are from that response.";
  }
  if (phase === "done") {
    return "The pool status was COMPLETED, and the answer below is from the answer API.";
  }
  if (phase === "stopped") {
    return "Status checks are stopped on this page. Submit again to start a new question.";
  }
  if (phase === "error") return error || "The request failed.";
  return direct
    ? "The next submit is a direct call. One response fills the output."
    : "The next submit is queued. Status is checked every 5 seconds, and the answer is loaded after COMPLETED.";
}

function stepMarker(index, step, phase) {
  if (phase === "done") return "done";
  if (phase === "error" && index === step) return "error";
  if (index < step) return "done";
  if (index === step) return "current";
  return "wait";
}

function statusTone(status) {
  const value = String(status || "").toUpperCase();
  if (value === "COMPLETED") return "ok";
  if (value === "ERROR" || value === "NOT FOUND") return "bad";
  return "wait";
}

function normalizeResult(data) {
  return {
    question: data?.question ?? "",
    questionId: data?.question_id ?? null,
    askedOn: data?.question_asked_on ?? null,
    answer: data?.answer ?? "",
    model: data?.answer_by_model ?? null,
    cost: data?.answer_cost ?? null,
    tokens: data?.answer_token ?? null,
    answerId: data?.answer_id ?? null,
    answeredOn: data?.answered_on_time ?? null,
  };
}

async function parseBody(res) {
  const text = await res.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return { detail: text };
  }
}

function messageFrom(data, status) {
  const detail = data?.detail;
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const text = detail
      .map((item) => item?.msg || item?.message || "")
      .filter(Boolean)
      .join(" ");
    if (text) return text;
  }
  return `The API returned ${status}.`;
}

function displayValue(value) {
  if (value == null || String(value).trim() === "") return "Not reported";
  return String(value);
}

function formatNumber(value) {
  if (value == null || value === "") return "Not reported";
  const number = Number(value);
  if (!Number.isFinite(number)) return "Not reported";
  return number.toLocaleString(undefined, { maximumFractionDigits: 6 });
}

function formatWhen(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return String(value);
  return date.toLocaleString();
}

function formatTime(value) {
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  return date.toLocaleTimeString();
}
