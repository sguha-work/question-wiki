import { useState } from "react";

export default function App() {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function ask() {
    if (!question.trim()) return;
    setLoading(true);
    setError("");
    setAnswer("");
    try {
      const res = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ question }),
      });
      if (!res.ok) throw new Error(`Request failed (${res.status})`);
      setAnswer((await res.json()).answer);
    } catch (e) {
      setError(e.message);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="page">
      <header>
        <h1>Question Wiki</h1>
      </header>
      <main>
        <div className="notice">
          This application is for single questions and answers only. It does not
          preserve any context, so follow-up questions will not work properly.
        </div>
        <label htmlFor="q">Your question</label>
        <div className="row">
          <input
            id="q"
            value={question}
            placeholder="Type your question here"
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask()}
          />
          <button onClick={ask} disabled={loading || !question.trim()}>
            {loading ? "Asking..." : "Ask"}
          </button>
        </div>
        <label>Response</label>
        <div className="response">
          {error ? <span className="error">{error}</span> : answer || (
            <span className="muted">The answer will appear here.</span>
          )}
        </div>
      </main>
    </div>
  );
}