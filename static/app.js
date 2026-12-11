"use strict";

const select = (id) => document.getElementById(id);
const notice = select("notice");
const profileForm = select("profile-form");
const settingsForm = select("settings-form");
const settingsDialog = select("settings");
const settingsResult = select("check-go-result");
const jobForm = select("job-form");
const source = select("job-source");
let token;
let activeRun;
let profileDirty = false;
let profileRevision;
let safeReview;
let jobInputRevision = 0;
let visibleRequirements = [];
let feedbackRun = null;
let generating = false;
let bulletEditor = null;

function message(text, isError = false) {
  if (isError) return showError("Something needs your attention", text);
  notice.textContent = text;
}

function showError(title, text, links = []) {
  const panel = select("error-summary");
  select("error-title").textContent = title;
  select("error-message").textContent = text;
  notice.textContent = "";
  const list = select("error-links");
  list.replaceChildren();
  if (/settings/i.test(text) && !links.length) {
    links = [{ id: "open-settings", label: "Open Settings" }];
  }
  for (const { id, label } of links) {
    const row = node("li");
    const link = node("a", label);
    link.href = "#" + id;
    link.addEventListener("click", (event) => {
      event.preventDefault();
      if (id === "open-settings") openSettings();
      else select(id)?.focus();
    });
    row.append(link);
    list.append(row);
  }
  panel.hidden = false;
  panel.focus();
  panel.scrollIntoView({ block: "start" });
}

function node(tag, text, className) {
  const element = document.createElement(tag);
  if (text) element.textContent = text;
  if (className) element.className = className;
  return element;
}

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Pursuit-Token": token },
    body: JSON.stringify(body),
  }).catch(() => { throw new Error("Pursuit Kit could not be reached. Check that the local app is running, then try again."); });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    const error = new Error(result?.error || (response.status === 429
      ? "Too many requests were made in a short time. Wait a moment, then try again."
      : "Pursuit Kit could not complete the request. Try again, or restart the local app if the problem continues."));
    if (Array.isArray(result?.issues)) error.issues = result.issues;
    error.code = result?.code;
    throw error;
  }
  return result;
}

async function encode(file) {
  if (!file?.size) return null;
  if (file.size > 6_000_000) throw new Error("Select a file under 6 MB.");
  const data = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("Could not read the file."));
    reader.onload = () => resolve(String(reader.result).split(",")[1]);
    reader.readAsDataURL(file);
  });
  return { name: file.name, data };
}

function action(form, handler) {
  if (!form) return;
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!token) return;
    const button = event.submitter || form.querySelector("button");
    button.disabled = true;
    try {
      await handler(new FormData(form));
    } catch (error) {
      if (form === jobForm && error.issues?.length) {
        showEvidenceIssues(error.issues);
      } else if (form === settingsForm) {
        settingsResult.textContent = error.message;
      } else {
        message(error.message, true);
      }
    } finally {
      button.disabled = false;
    }
  });
}

function listEmpty(list, text) {
  if (!list.children.length) list.append(node("li", text, "muted"));
}

async function refresh(initial = false) {
  const state = await api("/api/state");
  token = state.token;
  if (initial) {
    if (profileForm) {
      profileRevision = state.profileRevision;
      for (const [key, value] of Object.entries(state.profile)) {
        profileForm.elements.namedItem(key).value = value;
      }
    }
    settingsForm.elements.namedItem("model").value = state.settings.model;
  }
  select("key-status").textContent = state.settings.hasKey ? "OpenCode Go key configured." : "Add your OpenCode Go key before generating.";
  if (!jobForm) return state;
  select("profile-coverage").textContent = "Saved career evidence: " +
    Object.entries(state.profileCoverage).map(([section, count]) => section + " " + count).join(" · ");
  const references = select("reference-list");
  const options = select("reference-select");
  const previous = options.value;
  references.replaceChildren();
  options.replaceChildren(new Option("None", ""));
  for (const ref of state.references) {
    options.add(new Option(ref.name, ref.id));
    const item = node("li");
    item.append(node("span", ref.name + (ref.safeForReuse ? " · Safe list" : "")));
    const controls = node("div", "", "record-actions");
    const safe = node("button", ref.safeForReuse ? "Take off safe list" : "Add to safe list", "secondary");
    safe.type = "button";
    safe.setAttribute("aria-label", (ref.safeForReuse ? "Take off safe list: " : "Add to safe list: ") + ref.name);
    safe.addEventListener("click", async () => {
      safe.disabled = true;
      try {
        await api("/api/references/reuse", { id: ref.id, safeForReuse: !ref.safeForReuse });
        await refresh();
        message(ref.safeForReuse ? "Resume taken off the safe list." : "Resume added to the safe list.");
      } catch (error) {
        message(error.message, true);
      } finally {
        safe.disabled = false;
      }
    });
    const remove = node("button", "Remove", "secondary");
    remove.type = "button";
    remove.setAttribute("aria-label", `Remove ${ref.name}`);
    remove.addEventListener("click", async () => {
      try {
        await api("/api/references/remove", { id: ref.id });
        await refresh();
        message("Reference removed.");
      } catch (error) {
        message(error.message, true);
      }
    });
    controls.append(safe);
    if (ref.safeForReuse) {
      const confirm = node("button", "Confirm evidence", "secondary");
      confirm.type = "button";
      confirm.setAttribute("aria-label", "Confirm evidence for " + ref.name);
      confirm.addEventListener("click", () => openSafeReview(ref));
      controls.append(confirm);
    }
    controls.append(remove);
    item.append(controls);
    references.append(item);
  }
  if (state.references.some(({ id }) => id === previous)) options.value = previous;
  listEmpty(references, "No references saved yet.");

  const safeList = select("reuse-safe-list");
  safeList.disabled = !state.references.some((ref) => ref.safeForReuse);
  if (safeList.disabled) safeList.checked = false;

  const reuseHistory = select("reuse-history");
  const previousHistory = reuseHistory.value;
  const approved = state.runs.filter((item) => item.approved);
  reuseHistory.replaceChildren(new Option("Start from career notes", ""));
  if (approved.length) reuseHistory.add(new Option("Recommend an approved resume for this job", "recommended"));
  for (const item of approved) {
    const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(item.created));
    reuseHistory.add(new Option(`${item.label} · ${date}`, item.id));
  }
  if (Array.from(reuseHistory.options).some((option) => option.value === previousHistory)) reuseHistory.value = previousHistory;

  const history = select("history-list");
  history.replaceChildren();
  for (const item of state.runs) {
    const row = node("li");
    const date = new Intl.DateTimeFormat(undefined, { dateStyle: "medium" }).format(new Date(item.created));
    row.append(node("span", `${item.label} · ${date} · ${item.approved ? "Approved" : "Draft"}${item.revisedFrom ? " · Revised copy" : ""}`));
    const load = node("button", "Open", "secondary");
    load.type = "button";
    load.setAttribute("aria-label", item.revisedFrom ? `Open revised copy of ${item.label}` : `Open ${item.label}`);
    load.addEventListener("click", async () => {
      try {
        showRun(await api(`/api/runs/${item.id}`));
      } catch (error) {
        message(error.message, true);
      }
    });
    const controls = node("div", "", "record-actions");
    controls.append(load);
    if (item.approved) {
      const reuse = node("button", "Reuse for new job", "secondary");
      reuse.type = "button";
      reuse.setAttribute("aria-label", `Reuse ${item.label} for a new job`);
      reuse.addEventListener("click", () => {
        reuseHistory.value = item.id;
        reuseHistory.focus();
      });
      const print = node("a", "Print / Save PDF", "button secondary");
      print.href = `/print/${item.id}`;
      print.target = "_blank";
      print.rel = "noopener";
      print.setAttribute("aria-label", `Print or save PDF for ${item.label}`);
      const word = node("a", "Download Word (.docx)", "button secondary");
      word.href = `/docx/${item.id}`;
      word.setAttribute("aria-label", `Download Word for ${item.label}`);
      controls.append(reuse, print, word);
    }
    row.append(controls);
    history.append(row);
  }
  listEmpty(history, "No resumes generated yet.");
  return state;
}

async function openSafeReview(ref) {
  try {
    safeReview = { ref, ...await api(`/api/references/${ref.id}/bullets`) };
    const selectBullet = select("safe-bullet");
    selectBullet.replaceChildren();
    for (const [index, bullet] of safeReview.bullets.entries()) {
      const status = bullet.sourceId ? " · Confirmed" : bullet.stale ? " · Note changed" : "";
      selectBullet.add(new Option(`${index + 1}. ${bullet.imported.slice(0, 125)}${status}`, bullet.id));
    }
    select("safe-evidence-title").textContent = "Confirm evidence for " + ref.name;
    chooseSafeBullet();
    select("safe-evidence").showModal();
  } catch (error) {
    message(error.message, true);
  }
}

function chooseSafeBullet() {
  const candidate = safeReview.bullets.find((bullet) => bullet.id === select("safe-bullet").value);
  select("safe-wording").value = candidate?.text || "";
  select("safe-result").textContent = candidate?.stale
    ? "The saved note changed. Choose current evidence and confirm again."
    : candidate ? "" : "No bullets found. Paste one bullet per line into a new reference.";
  select("safe-evidence-form").querySelector("button").disabled = !candidate;
  const choices = select("safe-source");
  choices.replaceChildren(new Option("Choose a career note", ""));
  const terms = (value) => new Set(value.toLowerCase().match(/[a-z][a-z0-9]{3,}/g) || []);
  const words = terms(candidate?.text || "");
  const ranked = safeReview.evidence.map((record) => [
    record, [...terms(record.evidence)].filter((term) => words.has(term)).length,
  ]);
  for (const [record] of ranked.sort((a, b) => b[1] - a[1])) {
    choices.add(new Option(`Line ${record.line} · ${record.heading || record.category} · ${record.evidence.slice(0, 95)}`, record.id));
  }
  choices.value = candidate?.sourceId || "";
  showSafeNote();
}

function showSafeNote() {
  const record = safeReview.evidence.find((item) => item.id === select("safe-source").value);
  select("safe-note").textContent = record ? `${record.heading || record.category} · ${record.evidence}` : "";
  select("safe-confirm").checked = false;
}

select("safe-bullet")?.addEventListener("change", chooseSafeBullet);
select("safe-source")?.addEventListener("change", showSafeNote);
select("safe-wording")?.addEventListener("input", () => { select("safe-confirm").checked = false; });
select("close-safe-evidence")?.addEventListener("click", () => select("safe-evidence").close());
action(select("safe-evidence-form"), async () => {
  const bulletId = select("safe-bullet").value;
  const sourceId = select("safe-source").value;
  const text = select("safe-wording").value;
  try {
    await api("/api/references/confirm", { id: safeReview.ref.id, bulletId, sourceId, text,
      confirmed: select("safe-confirm").checked });
    Object.assign(safeReview.bullets.find((bullet) => bullet.id === bulletId), { text, sourceId, stale: false });
    const option = select("safe-bullet").selectedOptions[0];
    option.textContent = option.textContent.replace(/ · (Note changed|Confirmed)$/, "") + " · Confirmed";
    select("safe-confirm").checked = false;
    select("safe-result").textContent = "Confirmed. The wording is available for future drafts.";
  } catch (error) {
    select("safe-result").textContent = error.message;
  }
});

function showEvidenceIssues(issues, run = null) {
  const panel = select("evidence-issues");
  const list = select("evidence-issue-list");
  const hasNumbers = issues.some((issue) => issue.kind === "number");
  select("evidence-issues-summary").textContent = run
    ? "Verified bullets were saved below. Fix a proposal with the right evidence or discard it before approving."
    : hasNumbers
    ? "The draft was not saved. If a missing number is accurate, add it with context to the cited note and save your profile. For an unverified number or an unmatched note, try generating again."
    : "The draft was not saved because none of the proposals passed review. Check the reason shown for each bullet, then generate again.";
  list.replaceChildren();
  const links = [];
  for (const { kind, bullet, wording, missing, source, reason } of issues) {
    const row = node("article", "", "evidence-issue");
    row.id = "proposal-" + bullet;
    row.tabIndex = -1;
    links.push({ id: row.id, label: bullet ? "Review bullet " + bullet : "Review generation issue" });
    const heading = source?.heading || source?.category || (kind === "citation" ? "Source not verified" : "Rewrite needed");
    row.append(node("h3", bullet ? "Bullet " + bullet + " · " + heading : "Additional writing unavailable"));
    if (wording) row.append(node("p", "Proposed bullet: " + wording));
    if (kind === "number") row.append(node("p", "Missing from the cited note: " + missing.join(", ") + "."));
    if (kind === "citation") row.append(node("p", "The writer did not point to one identifiable career note. The fact may already be in your profile."));
    if (reason) row.append(node("p", reason));
    if (source) {
      const edit = node("a", "Edit this note (opens in a new tab)", "button secondary");
      edit.href = "/profile?line=" + encodeURIComponent(source.line) + "#career";
      edit.target = "_blank";
      edit.rel = "noopener";
      row.append(node("p", "Cited note: " + source.evidence), edit);
    }
    if (run) {
      if (wording) {
        const fix = node("button", "Fix proposal", "secondary");
        fix.type = "button";
        fix.setAttribute("aria-label", "Fix proposal " + bullet);
        fix.addEventListener("click", () => openBulletEditor(run, { proposal: bullet }, row, fix));
        row.append(fix);
      }
      const discard = node("button", "Discard proposal", "secondary");
      discard.type = "button";
      discard.setAttribute("aria-label", bullet ? "Discard proposal " + bullet : "Continue with saved bullets");
      discard.addEventListener("click", async () => {
        discard.disabled = true;
        try {
          const updated = await api("/api/runs/discard-proposal", { ...runVersion(run), bullet });
          showUpdatedDraft(updated);
          if (!updated.issues.length) message("Unresolved proposals discarded. Review the remaining bullets.");
        } catch (error) {
          message(error.message, true);
          discard.disabled = false;
        }
      });
      row.append(discard);
    }
    list.append(row);
  }
  select("review").hidden = !run;
  panel.hidden = false;
  showError(run ? "Your draft is saved. Review the flagged proposals." : "The new draft could not be saved.",
    run ? "The bullets that passed are available below. Flagged proposals are excluded until you review them."
      : "Open a flagged proposal to see the exact note or wording that needs attention.", links);
}

function focusCareerNote() {
  const career = select("career");
  if (!career) return false;
  const line = Number(new URLSearchParams(location.search).get("line"));
  const notes = career.value.split("\n");
  if (!Number.isInteger(line) || line < 1 || line > notes.length) return false;
  const start = notes.slice(0, line - 1).reduce((offset, note) => offset + note.length + 1, 0);
  career.focus();
  career.setSelectionRange(start, start + notes[line - 1].length);
  career.scrollTop = (line - 1) * (career.scrollHeight / notes.length);
  return true;
}

function showRun(run, focus = true) {
  bulletEditor = null;
  select("evidence-issues").hidden = true;
  select("error-summary").hidden = true;
  activeRun = run;
  const review = select("review");
  review.hidden = false;
  select("review-label").textContent = run.label;
  showJobMatch(run.requirements, false, run);
  const flagged = run.issues?.length || 0;
  const count = run.bullets.filter((bullet) => !bullet.removed).length;
  const removed = run.bullets.length - count;
  select("review-overview").textContent = `${count} ${count === 1 ? "bullet" : "bullets"} in this ${run.approved ? "approved resume" : "draft"}`
    + (flagged ? ` · ${flagged} ${flagged === 1 ? "proposal needs" : "proposals need"} attention` : "")
    + (!run.approved && removed ? ` · ${removed} removed and available to restore` : "");
  const reuseSummary = select("reuse-summary");
  reuseSummary.hidden = !run.reuse;
  if (run.reuse) {
    const kept = run.bullets.filter((bullet) => bullet.reused && !bullet.removed).length;
    const { unverified } = run.reuse;
    const result = kept ? `Reused ${kept} ${kept === 1 ? "bullet" : "bullets"}.`
      : run.reuse.kept ? "There are no reused bullets in this revision."
        : "No matching approved wording was reused. The draft uses your career notes.";
    const skipped = unverified ? ` Skipped ${unverified} potential ${unverified === 1 ? "match" : "matches"} that need clearer wording or a current source. Use Confirm evidence beside a safe-list resume, or update verified facts in Career profile.` : "";
    reuseSummary.textContent = result + skipped;
  }
  const rows = select("review-items");
  rows.replaceChildren();
  const shownProjectLinks = new Set();
  const reviewOrder = run.reviewOrder || run.bullets.map((_, index) => index);
  for (const index of reviewOrder) {
    const bullet = run.bullets[index];
    if (run.approved && bullet.removed) continue;
    const row = node("article", "", "claim");
    row.id = "review-bullet-" + index;
    row.tabIndex = -1;
    row.classList.toggle("removed", Boolean(bullet.removed));
    const generated = node("div");
    generated.append(node("h3", bullet.section), node("p", bullet.text));
    if (!bullet.removed && bullet.display_title && !shownProjectLinks.has(bullet.display_title)) {
      shownProjectLinks.add(bullet.display_title);
      generated.append(node("p", bullet.display_title, "project-title"));
      for (const { label, url } of bullet.project_links) {
        const link = node("a", label, "project-link");
        link.href = url;
        link.target = "_blank";
        link.rel = "noopener";
        generated.append(link);
      }
    }
    if (bullet.from_profile) generated.append(node("p", "Included from your saved notes.", "muted"));
    if (bullet.edited) generated.append(node("p", "Edited in this workspace.", "muted"));
    if (bullet.removed) generated.append(node("p", "Removed from this draft.", "muted"));
    if (!bullet.removed && bullet.text.split(/\s+/).length > 35) {
      generated.append(node("p", "Long bullet. Consider leading with the action and keeping the most relevant result.", "muted"));
    }
    if (bullet.reused) {
      const origin = bullet.reused.kind === "history" ? "Approved resume" : "Safe-list resume";
      generated.append(node("p", `Reused from ${origin.toLowerCase()}: ${bullet.reused.label}`, "muted"));
    }
    for (const id of bullet.requirementIds || []) {
      const requirement = run.requirements.find((item) => item.id === id);
      if (requirement) {
        const link = node("a", `${id} · ${requirement.priority}`, "project-link");
        link.href = "#job-requirement-" + id;
        link.title = requirement.quote;
        generated.append(link);
      }
    }
    const cited = node("div");
    cited.append(node("h3", "Career evidence"), node("p", bullet.source.heading), node("p", bullet.source.evidence));
    if (!run.approved) {
      const actions = node("div", "", "actions");
      const control = (name, handler) => {
        const button = node("button", name, "secondary");
        button.type = "button";
        button.setAttribute("aria-label", name + " bullet " + (index + 1));
        button.addEventListener("click", () => handler(button));
        actions.append(button);
      };
      if (bullet.removed) {
        control("Restore", (button) => changeBullet(run, index, "restore", button));
      } else {
        control("Edit", (button) => openBulletEditor(run, { index }, row, button));
        control("Remove", (button) => changeBullet(run, index, "remove", button));
        if (bullet.original) control("Restore original", (button) => changeBullet(run, index, "reset", button));
      }
      generated.append(actions);
    }
    row.append(generated, cited);
    rows.append(row);
  }
  select("approve").hidden = run.approved;
  select("approve").disabled = !count || Boolean(run.issues?.length);
  select("revise").hidden = !run.approved;
  const print = select("print-link");
  print.hidden = !run.approved;
  print.href = `/print/${run.id}`;
  const word = select("docx-link");
  word.hidden = !run.approved;
  word.href = `/docx/${run.id}`;
  if (run.issues?.length) showEvidenceIssues(run.issues, run);
  else if (focus) review.focus();
}

function runVersion(run) {
  return { id: run.id, revision: run.revision ?? 0 };
}

function showUpdatedDraft(run, index = null) {
  const feedback = feedbackRun?.id === run.id ? requirementFeedback() : [];
  showRun(run, index === null);
  for (const item of feedback) {
    const comment = select("requirement-comment-" + item.id);
    if (comment) {
      comment.value = item.comment;
      select("requirement-action-" + item.id).value = item.action;
      comment.closest("details").open = true;
    }
  }
  if (index !== null && !run.issues?.length) select("review-bullet-" + index)?.focus();
}

async function changeBullet(run, index, action, button) {
  if (bulletEditor) {
    bulletEditor.querySelector("textarea").focus();
    return;
  }
  button.disabled = true;
  try {
    const updated = await api("/api/runs/bullet", { ...runVersion(run), index, action });
    if (activeRun?.id !== run.id) return;
    showUpdatedDraft(updated, index);
    if (!updated.issues?.length) message(action === "remove" ? "Bullet removed. You can restore it before approval." : "Bullet restored.");
  } catch (error) {
    showError("Could not update this bullet", error.message);
  } finally {
    button.disabled = false;
  }
}

async function openBulletEditor(run, target, row, trigger) {
  if (bulletEditor) {
    bulletEditor.querySelector("textarea").focus();
    return;
  }
  trigger.disabled = true;
  const request = { ...runVersion(run), ...target };
  try {
    const details = await api("/api/runs/bullet-editor", request);
    if (bulletEditor || activeRun?.id !== run.id || runVersion(activeRun).revision !== request.revision) return;
    const form = node("form", "", "bullet-editor");
    const fields = node("div", "", "fields");
    const wordingField = node("div");
    const notesField = node("div");
    const wordingLabel = node("label", "Bullet wording");
    const wording = node("textarea");
    wording.required = true;
    wording.rows = 4;
    wording.maxLength = 420;
    wording.value = details.text;
    wordingLabel.append(wording);
    const quality = node("p", "", "muted");
    const updateQuality = () => {
      const words = wording.value.trim().split(/\s+/).filter(Boolean).length;
      const terms = (wording.value.match(/\b[A-Z]{2,}\b/g) || []).length;
      quality.textContent = `${words} words.` + (words > 35 ? " Consider shortening to one main accomplishment." : "")
        + (terms >= 5 ? " Check whether each acronym helps the reader." : "");
    };
    updateQuality();
    wording.addEventListener("input", updateQuality);
    wordingField.append(wordingLabel, quality);

    const noteLabel = node("label", "Evidence note");
    const note = node("select");
    note.required = true;
    note.add(new Option("Choose the career note that supports this bullet", ""));
    for (const record of details.notes) {
      note.add(new Option(`${record.heading || record.category} · ${record.evidence.slice(0, 95)}`, record.id));
    }
    note.value = details.sourceId;
    noteLabel.append(note);
    const noteText = node("p", "", "muted");
    const sourceLink = node("a", "Open this note in Career profile (new tab)");
    sourceLink.target = "_blank";
    sourceLink.rel = "noopener";
    const showNote = () => {
      const record = details.notes.find((item) => item.id === note.value);
      noteText.textContent = record?.evidence || "Choose a note to check the wording against.";
      sourceLink.hidden = !record;
      if (record) sourceLink.href = "/profile?line=" + encodeURIComponent(record.line) + "#career";
    };
    note.addEventListener("change", showNote);
    showNote();
    notesField.append(noteLabel, noteText, sourceLink);
    fields.append(wordingField, notesField);

    const controls = node("div", "", "actions");
    const save = node("button", "Save bullet");
    const shorten = node("button", "Suggest shorter wording", "secondary");
    const cancel = node("button", "Cancel edit", "secondary");
    shorten.type = cancel.type = "button";
    controls.append(save, shorten, cancel);
    const result = node("p", "", "bullet-editor-status");
    result.setAttribute("role", "status");
    result.tabIndex = -1;
    const requirementIds = run.bullets[target.index]?.requirementIds || [];
    const linked = (run.requirements || []).filter((item) => requirementIds.includes(item.id));
    if (linked.length) {
      const context = node("details");
      context.append(node("summary", "Related job requirements"));
      for (const item of linked) context.append(node("p", item.id + " · " + item.quote));
      form.append(context);
    }
    form.append(fields, controls, result);
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      submit(false);
    });
    shorten.addEventListener("click", () => { if (form.reportValidity()) submit(true); });
    cancel.addEventListener("click", () => {
      form.remove();
      bulletEditor = null;
      trigger.focus();
    });
    async function submit(suggest) {
      save.disabled = shorten.disabled = cancel.disabled = true;
      result.textContent = suggest ? "Checking a shorter version against this note…" : "Checking the wording against this note…";
      const payload = { ...request, text: wording.value, sourceId: note.value, action: "save" };
      if (!suggest) wording.readOnly = note.disabled = true;
      try {
        const response = await api(suggest ? "/api/runs/shorten-bullet" : "/api/runs/bullet", payload);
        if (!form.isConnected) return;
        if (suggest) {
          if (note.value !== payload.sourceId || wording.value !== payload.text) {
            result.textContent = "The wording or evidence changed. Ask for a new suggestion when ready.";
            return;
          }
          wording.value = response.text;
          updateQuality();
          result.textContent = "Review the suggested wording and save it when ready.";
          wording.focus();
        } else {
          showUpdatedDraft(response, target.index ?? response.bullets.length - 1);
          if (!response.issues?.length) message("Bullet saved.");
        }
      } catch (error) {
        if (!form.isConnected) return;
        result.textContent = error.message;
        result.focus();
      } finally {
        save.disabled = shorten.disabled = cancel.disabled = false;
        if (!suggest) wording.readOnly = note.disabled = false;
      }
    }
    row.append(form);
    bulletEditor = form;
    wording.focus();
  } catch (error) {
    showError("Could not open the bullet editor", error.message);
  } finally {
    trigger.disabled = false;
  }
}

function showJobMatch(requirements, focus = false, run = null) {
  const panel = select("job-match");
  panel.hidden = !requirements;
  feedbackRun = run;
  visibleRequirements = requirements || [];
  if (!requirements) return;
  const apply = select("apply-requirements");
  apply.hidden = !requirements.length;
  apply.textContent = run ? "Apply feedback and regenerate" : "Generate with feedback";
  const list = select("job-match-items");
  list.replaceChildren();
  select("job-match-summary").textContent = requirements.length
    ? (run ? "Open any requirement to leave a comment, then choose Apply feedback and regenerate to create a new draft."
      : "Open any requirement to leave a comment or change what the draft emphasizes. Related experience can show transferable skills.")
    : "No distinct requirements were found. Paste the role’s duties and qualifications for a clearer match.";
  const status = { direct: "Direct evidence", adjacent: "Related evidence", gap: "No evidence found" };
  for (const item of requirements) {
    const row = node("details", "", "requirement");
    row.id = "job-requirement-" + item.id;
    row.append(node("summary", `${item.id} · ${item.priority} · ${status[item.status]} · ${item.quote}`));
    if (item.review) row.append(node("p", item.review));
    for (const note of item.notes) {
      const link = node("a", note.heading || `Career note at line ${note.line}`);
      link.href = "/profile?line=" + encodeURIComponent(note.line) + "#career";
      link.target = "_blank";
      link.rel = "noopener";
      const line = node("p");
      line.append(link, document.createTextNode(" · " + note.text));
      row.append(line);
    }
    const action = node("select");
    action.id = "requirement-action-" + item.id;
    action.add(new Option("Use normally", "normal"));
    action.add(new Option("Prioritize this requirement", "prioritize"));
    action.add(new Option("Leave this requirement out", "omit"));
    action.value = item.action || "normal";
    const actionLabel = node("label", "Draft action for " + item.id);
    actionLabel.append(action);
    const comment = node("textarea");
    comment.id = "requirement-comment-" + item.id;
    comment.rows = 2;
    comment.maxLength = 500;
    comment.placeholder = "Optional guidance, e.g. highlight my deployment work";
    comment.value = item.comment || "";
    const commentLabel = node("label", "Comment for " + item.id);
    commentLabel.append(comment);
    if (item.comment || item.action && item.action !== "normal") row.open = true;
    row.append(actionLabel, commentLabel);
    list.append(row);
  }
  if (focus) panel.focus();
}

function requirementFeedback() {
  return visibleRequirements.map(({ id, quote }) => ({
    id, quote, action: select("requirement-action-" + id).value,
    comment: select("requirement-comment-" + id).value.trim(),
  })).filter((item) => item.action !== "normal" || item.comment);
}

select("match-job")?.addEventListener("click", async (event) => {
  if (!token || !jobForm.reportValidity()) return;
  const button = event.currentTarget;
  const revision = jobInputRevision;
  const form = new FormData(jobForm);
  button.disabled = true;
  try {
    const { requirements } = await api("/api/job-match", {
      job: form.get("job") || "", url: form.get("url") || "", file: await encode(form.get("file")),
    });
    if (revision === jobInputRevision) {
      showJobMatch(requirements, true);
      message("Job requirements matched. Review the evidence or generate a draft.");
    }
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = false;
  }
});

jobForm?.addEventListener("input", (event) => {
  if (event.target === source || ["job", "url", "file"].includes(event.target.name)) {
    jobInputRevision += 1;
    showJobMatch();
  }
});

source?.addEventListener("change", () => {
  for (const id of ["paste", "link", "file"]) {
    const field = select(`source-${id}`);
    field.hidden = id !== source.value;
    const input = field.querySelector("input, textarea");
    input.disabled = field.hidden;
    input.required = !field.hidden;
  }
});

profileForm?.addEventListener("input", () => { profileDirty = true; });
if (profileForm) {
  window.addEventListener("beforeunload", (event) => {
    if (profileDirty) {
      event.preventDefault();
      event.returnValue = "";
    }
  });
}
action(profileForm, async (form) => {
  const values = Object.fromEntries(form);
  const payload = { ...values, careerRevision: profileRevision };
  let saved;
  try {
    saved = await api("/api/profile", payload);
  } catch (error) {
    if (error.code !== "profile_reduction") throw error;
    if (!window.confirm(error.message)) {
      message("Profile replacement cancelled. Your saved notes are unchanged.");
      return;
    }
    saved = await api("/api/profile", { ...payload, confirmReduction: true });
  }
  profileRevision = saved.careerRevision;
  profileDirty = false;
  message("Career profile saved.");
});

function openSettings() {
  if (!settingsDialog.open) settingsDialog.showModal();
}

select("open-settings").addEventListener("click", openSettings);
if (location.hash === "#settings") openSettings();

settingsDialog.addEventListener("close", () => {
  settingsForm.elements.namedItem("key").value = "";
  if (location.hash === "#settings") history.replaceState(null, "", location.pathname + location.search);
});

action(settingsForm, async (form) => {
  await api("/api/settings", Object.fromEntries(form));
  settingsForm.elements.namedItem("key").value = "";
  await refresh();
  settingsResult.textContent = "Settings saved.";
});

select("check-go").addEventListener("click", async (event) => {
  const button = event.currentTarget;
  const result = settingsResult;
  if (settingsForm.elements.namedItem("key").value) {
    result.textContent = "Save the new key before testing it.";
    return;
  }
  button.disabled = true;
  result.textContent = "Checking Go access…";
  try {
    const { limited } = await api("/api/settings/check", {});
    result.textContent = limited.length
      ? `Go key accepted. Usage limit reached: ${limited.join(", ")}.`
      : "Go key accepted. The usage endpoint reports no limit reached.";
  } catch (error) {
    result.textContent = error.message;
  } finally {
    button.disabled = false;
  }
});

action(select("import-form"), async (form) => {
  const file = await encode(form.get("file"));
  const data = await api("/api/extract", { file });
  const career = select("career");
  const next = `${career.value.trimEnd()}\n\n# Imported notes\n${data.content}\n`;
  if (next.length > career.maxLength) throw new Error("The imported notes exceed the profile limit. Add a smaller document.");
  career.value = next;
  profileDirty = true;
  career.focus();
  message("Notes appended. Review and save your profile to use them.");
});

action(select("reference-form"), async (form) => {
  const file = await encode(form.get("file"));
  const safeForReuse = form.has("safeForReuse");
  await api("/api/references", { name: form.get("name"), content: form.get("content"), file, safeForReuse });
  select("reference-form").reset();
  await refresh();
  message(safeForReuse ? "Reference saved to the safe list." : "Reference saved.");
});

async function startDraft(form, fromRun = null) {
  if (generating) return;
  const preferences = !feedbackRun || fromRun ? requirementFeedback() : [];
  const progress = select("draft-progress");
  const button = select("generate");
  const apply = select("apply-requirements");
  const match = select("match-job");
  generating = true;
  button.disabled = apply.disabled = match.disabled = true;
  jobForm.setAttribute("aria-busy", "true");
  select("error-summary").hidden = true;
  select("evidence-issues").hidden = true;
  notice.textContent = "";
  progress.hidden = false;
  select("draft-progress-title").textContent = "Preparing your draft";
  select("draft-progress-detail").textContent = "Reading the job description and gathering your feedback.";
  button.textContent = "Generating draft…";
  progress.focus();
  try {
    const payload = fromRun
      ? { ...fromRun.draftOptions, job: fromRun.job, role: fromRun.role, label: fromRun.label }
      : { ...Object.fromEntries(form), file: await encode(form.get("file")), reuseSafeList: form.has("reuseSafeList") };
    select("draft-progress-title").textContent = "Drafting and checking evidence";
    select("draft-progress-detail").textContent = "Pursuit Kit is applying your feedback and checking proposed bullets against your career notes. This can take about a minute.";
    const run = await api("/api/generate", { ...payload, requirementPreferences: preferences });
    showRun(run);
    if (!run.issues?.length) message("Draft ready for review.");
    await refresh().catch((error) => showError("Draft saved. History could not refresh.", error.message));
  } catch (error) {
    if (error.issues?.length) showEvidenceIssues(error.issues);
    else showError("Could not generate a new draft", error.message);
  } finally {
    progress.hidden = true;
    button.textContent = "Generate draft";
    button.disabled = apply.disabled = match.disabled = false;
    jobForm.removeAttribute("aria-busy");
    generating = false;
  }
}

action(jobForm, (form) => startDraft(form));

select("apply-requirements")?.addEventListener("click", () => {
  if (!token || (!feedbackRun && !jobForm.reportValidity())) return;
  startDraft(feedbackRun ? null : new FormData(jobForm), feedbackRun);
});

select("approve")?.addEventListener("click", async () => {
  if (!activeRun) return;
  if (bulletEditor) {
    bulletEditor.querySelector("textarea").focus();
    return;
  }
  const request = runVersion(activeRun);
  const button = select("approve");
  button.disabled = true;
  try {
    const run = await api("/api/approve", request);
    if (activeRun.id === request.id) {
      showRun(run, false);
      select("print-link").focus();
    }
    await refresh();
    message("Resume approved. Download Word or open the printable version to save a PDF.");
  } catch (error) {
    message(error.message, true);
  } finally {
    button.disabled = !activeRun?.bullets.some((bullet) => !bullet.removed) || Boolean(activeRun?.issues?.length);
  }
});

select("revise")?.addEventListener("click", async (event) => {
  if (!activeRun?.approved) return;
  const button = event.currentTarget;
  const request = runVersion(activeRun);
  button.disabled = true;
  try {
    const copy = await api("/api/runs/revise", request);
    if (activeRun.id === request.id) showRun(copy);
    await refresh();
    message("Editable copy created. The approved original is in History.");
  } catch (error) {
    showError("Could not create an editable copy", error.message);
  } finally {
    button.disabled = false;
  }
});

refresh(true)
  .then(({ settings, profile }) => {
    if (focusCareerNote()) {
      message("Review the selected note. Save any verified changes, then return to your draft tab.");
    } else {
      message(profileForm ? "Update your career details, then save your profile."
        : settings.hasKey && profile.name ? "Ready to draft a resume."
        : "Save your career profile and Go key to generate your first resume.");
    }
  })
  .catch((error) => message(error.message, true));
