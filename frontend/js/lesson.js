import { api } from "./api.js";
import { initAppShell } from "./layout.js";
import { escapeHTML, showToast } from "./utils.js";

const params = new URLSearchParams(window.location.search);
const lessonId = params.get("id") || "l1-what-is-a-stock";

function renderVideoSlot(video) {
  const slot = document.getElementById("lessonVideoSlot");
  const trWrap = document.getElementById("lessonTranscriptWrap");
  const trText = document.getElementById("lessonTranscriptText");

  if (!video || !video.enabled) {
    slot.innerHTML = `<div class="empty-state" style="padding:24px;"><p class="text-muted">Video for this lesson is coming soon.</p></div>`;
    return;
  }

  if (video.transcript) {
    trWrap.style.display = "block";
    trText.textContent = video.transcript;
  }

  const aiBadge = video.aiGenerated
    ? `<span class="badge badge--info" style="position:absolute;top:10px;left:10px;z-index:2;">AI-generated presenter</span>`
    : "";

  if (video.provider === "youtube" && video.youtubeId) {
    const safeId = encodeURIComponent(video.youtubeId);
    slot.innerHTML = `
      ${aiBadge}
      <button type="button" class="btn btn--primary" id="playYtBtn">Play Video (${escapeHTML(video.title || "Lesson")})</button>
    `;
    document.getElementById("playYtBtn").addEventListener("click", () => {
      slot.innerHTML = `
        ${aiBadge}
        <iframe src="https://www.youtube-nocookie.com/embed/${safeId}?autoplay=1" title="${escapeHTML(video.title || "Lesson video")}" allow="autoplay; encrypted-media" allowfullscreen></iframe>
      `;
    });
  } else if (video.provider === "mp4" && video.mp4Url) {
    slot.innerHTML = `
      ${aiBadge}
      <video controls preload="none" src="${escapeHTML(video.mp4Url)}"></video>
    `;
  } else {
    slot.innerHTML = `<div class="empty-state" style="padding:24px;"><p class="text-muted">Video for this lesson is coming soon.</p></div>`;
  }
}

function renderBlocks(blocks) {
  const host = document.getElementById("lessonBlocks");
  host.innerHTML = (blocks || [])
    .map((b) => {
      if (b.type === "heading") return `<h3>${escapeHTML(b.text)}</h3>`;
      if (b.type === "paragraph") return `<p class="text-secondary">${escapeHTML(b.text)}</p>`;
      if (b.type === "list") {
        return `<ul style="padding-left:20px;margin:0;display:flex;flex-direction:column;gap:4px;">${(b.items || []).map((it) => `<li class="text-secondary">${escapeHTML(it)}</li>`).join("")}</ul>`;
      }
      if (b.type === "callout") {
        const cls = b.variant === "warn" ? "alert--warn" : "alert--info";
        return `<div class="alert ${cls}"><span>${escapeHTML(b.text)}</span></div>`;
      }
      return "";
    })
    .join("");
}

function renderQuiz(quiz) {
  const host = document.getElementById("quizBody");
  if (!quiz || !quiz.length) {
    host.innerHTML = `<p class="text-muted">No quiz for this lesson.</p>`;
    return;
  }

  let currentIdx = 0;
  const chosenAnswers = new Array(quiz.length).fill(null);

  function renderStep() {
    const q = quiz[currentIdx];
    host.innerHTML = `
      <div style="display:flex;flex-direction:column;gap:12px;">
        <div class="text-muted" style="font-size:0.8125rem;">Question ${currentIdx + 1} of ${quiz.length}</div>
        <h3>${escapeHTML(q.question)}</h3>
        <div style="display:flex;flex-direction:column;gap:8px;">
          ${q.options
            .map(
              (opt, i) => `
            <label style="display:flex;align-items:center;gap:10px;padding:10px 12px;border:1px solid var(--border-subtle);border-radius:var(--radius-md);cursor:pointer;">
              <input type="radio" name="quizOpt" value="${i}" ${chosenAnswers[currentIdx] === i ? "checked" : ""} />
              <span>${escapeHTML(opt)}</span>
            </label>
          `
            )
            .join("")}
        </div>
        <div id="quizInstantFeedback"></div>
        <div style="display:flex;justify-content:space-between;gap:8px;">
          <button type="button" class="btn btn--secondary btn--sm" id="quizPrevBtn" ${currentIdx === 0 ? "disabled" : ""}>Previous</button>
          <button type="button" class="btn btn--primary btn--sm" id="quizNextBtn">${currentIdx === quiz.length - 1 ? "Submit Quiz" : "Next Question"}</button>
        </div>
      </div>
    `;

    host.querySelectorAll('input[name="quizOpt"]').forEach((r) => {
      r.addEventListener("change", () => {
        chosenAnswers[currentIdx] = Number(r.value);
        const isRight = chosenAnswers[currentIdx] === q.correctIndex;
        document.getElementById("quizInstantFeedback").innerHTML = `
          <div class="alert ${isRight ? "alert--gain" : "alert--warn"}">
            <span><strong>${isRight ? "Correct!" : "Not quite:"}</strong> ${escapeHTML(q.explanation)}</span>
          </div>
        `;
      });
    });

    document.getElementById("quizPrevBtn").addEventListener("click", () => {
      if (currentIdx > 0) { currentIdx--; renderStep(); }
    });

    document.getElementById("quizNextBtn").addEventListener("click", async () => {
      if (chosenAnswers[currentIdx] === null) {
        showToast("Please select an answer first.", "error");
        return;
      }
      if (currentIdx < quiz.length - 1) {
        currentIdx++;
        renderStep();
        return;
      }
      try {
        const res = await api.post(`/learn/lessons/${encodeURIComponent(lessonId)}/quiz/`, {
          answers: chosenAnswers,
        });
        host.innerHTML = `
          <div class="alert ${res.passed ? "alert--gain" : "alert--warn"}" style="margin-bottom:12px;">
            <span><strong>Score: ${res.score} / ${res.total}</strong> — ${res.passed ? "Passed! Lesson marked complete." : "Score 3/4 to pass, or retry anytime."}</span>
          </div>
          <button type="button" class="btn btn--secondary btn--sm" id="retryQuizBtn">Retry Quiz</button>
        `;
        document.getElementById("retryQuizBtn").addEventListener("click", () => {
          chosenAnswers.fill(null);
          currentIdx = 0;
          renderStep();
        });
      } catch (err) {
        showToast(err.message, "error");
      }
    });
  }

  renderStep();
}

async function loadLesson() {
  try {
    const data = await api.get(`/learn/lessons/${encodeURIComponent(lessonId)}/`);
    const l = data.lesson;
    document.getElementById("lessonTitle").textContent = l.title;
    document.getElementById("lessonMeta").textContent = `Level ${l.level} · ${l.estimatedMinutes} min · ${data.progress.status}`;
    renderVideoSlot(l.video);
    renderBlocks(l.blocks);
    document.getElementById("lessonTakeaways").innerHTML = (l.keyTakeaways || [])
      .map((t) => `<li class="text-secondary">${escapeHTML(t)}</li>`)
      .join("");
    renderQuiz(l.quiz);

    if (data.prev_lesson_id) {
      const p = document.getElementById("prevLessonBtn");
      p.style.display = "inline-flex";
      p.href = `/pages/lesson.html?id=${encodeURIComponent(data.prev_lesson_id)}`;
    }
    if (data.next_lesson_id) {
      const n = document.getElementById("nextLessonBtn");
      n.style.display = "inline-flex";
      n.href = `/pages/lesson.html?id=${encodeURIComponent(data.next_lesson_id)}`;
    }
    if (l.tryIt?.target) {
      const t = document.getElementById("tryItBtn");
      t.style.display = "inline-flex";
      t.textContent = l.tryIt.label || "Try It";
      t.href = `/pages/${l.tryIt.target}.html`;
    }
  } catch (err) {
    showToast(err.message, "error");
  }
}

document.getElementById("markDoneBtn").addEventListener("click", async () => {
  try {
    await api.post(`/learn/lessons/${encodeURIComponent(lessonId)}/progress/`, { status: "completed" });
    showToast("Lesson marked as completed!", "success");
    await loadLesson();
  } catch (err) {
    showToast(err.message, "error");
  }
});

initAppShell({ pageId: "learn", pageTitle: "Lesson" }).then((ok) => {
  if (ok) loadLesson();
});
