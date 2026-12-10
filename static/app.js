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

function message(text, isError = false) {
  notice.textContent = text;
  notice.classList.toggle("error", isError);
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
  });
  const result = await response.json();
  if (!response.ok) {
    const error = new Error(result.error || "The request failed.");
    if (Array.isArray(result.issues)) error.issues = result.issues;
    error.code = result.code;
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
    const button = form.querySelector("button");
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
        notice.scrollIntoView({ block: "nearest" });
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
    controls.append(safe, remove);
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
    row.append(node("span", `${item.label} · ${date} · ${item.approved ? "Approved" : "Draft"}`));
    const load = node("button", "Open", "secondary");
    load.type = "button";
    load.setAttribute("aria-label", `Open ${item.label}`);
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
      controls.append(reuse, print);
    }
    row.append(controls);
    history.append(row);
  }
  listEmpty(history, "No resumes generated yet.");
  return state;
}

function showEvidenceIssues(issues) {
  const panel = select("evidence-issues");
  const list = select("evidence-issue-list");
  const hasNumbers = issues.some((issue) => issue.kind === "number");
  select("evidence-issues-summary").textContent = hasNumbers
    ? "The draft was not saved. If a missing number is accurate, add it with context to the cited note and save your profile. For an unverified number or an unmatched note, try generating again."
    : "The draft was not saved because the model cited notes the app could not match. Generate again. Your career notes may already contain the right evidence.";
  list.replaceChildren();
  for (const { kind, bullet, wording, missing, source } of issues) {
    const row = node("article", "", "evidence-issue");
    if (kind === "citation") {
      row.append(
        node("h3", "Bullet " + bullet + " · Source not verified"),
        node("p", "Proposed bullet: " + wording),
        node("p", "The model did not provide a quote that identifies a single career note."),
      );
      list.append(row);
      continue;
    }
    const heading = source.heading || source.category || "Career notes";
    const edit = node("a", "Edit this note (opens in a new tab)", "button secondary");
    edit.href = "/profile?line=" + encodeURIComponent(source.line) + "#career";
    edit.target = "_blank";
    edit.rel = "noopener";
    row.append(
      node("h3", "Bullet " + bullet + " · " + heading),
      node("p", "Missing from the cited note: " + missing.join(", ") + "."),
      node("p", "Proposed bullet: " + wording),
      node("p", "Cited note: " + source.evidence),
      edit,
    );
    list.append(row);
  }
  select("review").hidden = true;
  panel.hidden = false;
  message("Review the draft evidence before generating again.", true);
  panel.focus();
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
  select("evidence-issues").hidden = true;
  activeRun = run;
  const review = select("review");
  review.hidden = false;
  select("review-label").textContent = run.label;
  const reuseSummary = select("reuse-summary");
  reuseSummary.hidden = !run.reuse;
  if (run.reuse) {
    const { kept, unverified } = run.reuse;
    const result = kept ? `Reused ${kept} ${kept === 1 ? "bullet" : "bullets"}.`
      : "No matching approved wording was reused. The draft uses your career notes.";
    const skipped = unverified ? ` Skipped ${unverified} potential ${unverified === 1 ? "match" : "matches"} without a unique current career note. If accurate, add or update the evidence in Career profile.` : "";
    reuseSummary.textContent = result + skipped;
  }
  const rows = select("review-items");
  rows.replaceChildren();
  const shownProjectLinks = new Set();
  for (const bullet of run.bullets) {
    const row = node("article", "", "claim");
    const generated = node("div");
    generated.append(node("h3", bullet.section), node("p", bullet.text));
    if (bullet.display_title && !shownProjectLinks.has(bullet.display_title)) {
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
    if (bullet.reused) {
      const origin = bullet.reused.kind === "history" ? "Approved resume" : "Safe-list resume";
      generated.append(node("p", `Reused from ${origin.toLowerCase()}: ${bullet.reused.label}`, "muted"));
    }
    const cited = node("div");
    cited.append(node("h3", "Career evidence"), node("p", bullet.source.heading), node("p", bullet.source.evidence));
    row.append(generated, cited);
    rows.append(row);
  }
  select("approve").hidden = run.approved;
  const print = select("print-link");
  print.hidden = !run.approved;
  print.href = `/print/${run.id}`;
  if (focus) review.focus();
}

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

action(jobForm, async (form) => {
  select("evidence-issues").hidden = true;
  const file = await encode(form.get("file"));
  const button = select("generate");
  button.textContent = "Generating…";
  message("Generating a draft. This can take a minute.");
  try {
    const run = await api("/api/generate", { ...Object.fromEntries(form), file, reuseSafeList: form.has("reuseSafeList") });
    showRun(run);
    message("Draft ready for review.");
    await refresh();
  } finally {
    button.textContent = "Generate draft";
  }
});

select("approve")?.addEventListener("click", async () => {
  if (!activeRun) return;
  const id = activeRun.id;
  const button = select("approve");
  button.disabled = true;
  try {
    const run = await api("/api/approve", { id });
    if (activeRun.id === id) {
      showRun(run, false);
      select("print-link").focus();
    }
    await refresh();
    message("Resume approved. Open the printable version to save a PDF.");
  } catch (error) {
    message(error.message, true);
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
