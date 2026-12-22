(() => {
  const el = id => document.getElementById(id);
  const access = document.querySelector(".career-access");
  if (access) {
    const showHelp = () => access.classList.remove("dismissed");
    access.addEventListener("pointerenter", showHelp);
    access.addEventListener("focusin", showHelp);
    access.querySelector("button").addEventListener("click", event => {
      event.currentTarget.focus();
      showHelp();
    });
    document.addEventListener("keydown", event => {
      if (event.key === "Escape") access.classList.add("dismissed");
    });
  }
  const form = el("source-editor");
  const fields = form.elements;
  const local = !!el("profile-form");
  let current;
  const element = (tag, text) => {
    const item = document.createElement(tag);
    item.textContent = text;
    return item;
  };
  const status = text => { el("review-status").textContent = text; };
  const button = (text, click) => {
    const control = element("button", text);
    control.type = "button";
    control.className = "secondary";
    control.onclick = click;
    return control;
  };

  async function request(payload) {
    if (local) return api("/api/career", payload);
    const body = new URLSearchParams({...payload, csrf: document.querySelector('[name="csrf"]').value});
    const response = await fetch("/career", {method: "POST", body});
    const result = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(result.error || "Refresh your profile and try again.");
    return result;
  }

  async function update(payload) {
    try {
      if (local && profileDirty) throw new Error("Save your career notes before comparing sources.");
      const next = await request({...payload, revision: current.revision});
      render(next);
      if (payload.action === "import") {
        form.reset();
        toggle(false);
        syncGroup();
      }
    } catch (error) { status(error.message); }
  }

  function toggle(open) {
    form.hidden = !open;
    el("add-source").setAttribute("aria-expanded", String(open));
    el("add-source").textContent = open ? "Close editor" : "+ Add a source";
    if (open) fields.kind.focus();
  }
  el("add-source").onclick = () => toggle(form.hidden);
  function syncGroup() {
    const group = current.groups.find(g => g.id === fields.group.value);
    el("new-group").hidden = !!group;
    fields.heading.required = !group;
    fields.compare.length = 1;
    for (const note of group?.notes || []) fields.compare.add(new Option(note, note));
  }
  fields.group.onchange = syncGroup;
  form.onsubmit = event => {
    event.preventDefault();
    const {kind, label, category, group, heading, title, compare, content} = Object.fromEntries(new FormData(form));
    if (!current) return;
    const key = (kind + " · " + label.trim()).toLowerCase().replace(/\s+/g, " ").replace(/\.$/, "");
    const existing = current.sources.some(s => s.group.id === group &&
      s.source.toLowerCase().replace(/\s+/g, " ").replace(/\.$/, "") === key);
    if (existing && !confirm("Replace the previous excerpts for this role and source?")) return;
    update({action: "import", kind, label, category, group, heading, compare,
      content: (title.trim() ? "## " + title.trim() + "\n" : "") + content});
  };

  function listNotes() {
    const query = el("find-note").value.toLowerCase();
    const list = el("editable");
    list.replaceChildren();
    for (const item of current.editable) {
      const group = current.groups.find(g => g.id === item.group);
      if (!(group.heading + " " + item.selected).toLowerCase().includes(query)) continue;
      const label = element("label", item.key === "@heading" ? group.category + " · Heading" : group.heading || group.category);
      const input = element("textarea", "");
      input.rows = 2;
      input.value = item.selected;
      input.maxLength = 500;
      label.append(input);
      list.append(label, button("Save change", () => update({action:"resolve", id:item.id, value:input.value})));
    }
  }
  el("find-note").oninput = listNotes;

  function render(view) {
    current = view;
    listNotes();
    const groupName = id => {
      const group = view.groups.find(g => g.id === id);
      return group.heading || group.category;
    };
    const active = fields.group.value;
    fields.group.replaceChildren(...view.groups.map(g => new Option(groupName(g.id), g.id)), new Option("New role or project", ""));
    if (active) fields.group.value = active;
    syncGroup();
    el("profile-preview").textContent = view.preview;
    const count = view.pending.length;
    status(count ? count + " to review · Unconfirmed facts stay out of new drafts." :
      "All caught up. Add a resume, LinkedIn excerpt or new note to compare facts.");
    el("decisions-label").textContent = "Saved decisions · " + view.resolved.length;
    el("sources-label").textContent = "Imported sources · " + view.sources.length;
    for (const id of ["decisions", "review-list", "sources"]) el(id).replaceChildren();
    for (const source of view.sources) {
      const line = element("div", "");
      line.className = "source-row";
      line.append(element("span", source.source + " · " + groupName(source.group.id) + " · " + source.updated.slice(0,10)),
        button("Remove", () => {
          if (confirm("Remove these excerpts from the career library?")) {
            update({action:"remove", source:source.source, group:source.group.id});
          }
        }));
      el("sources").append(line);
    }
    for (const item of [...view.pending, ...view.resolved]) {
      const saved = "selected" in item;
      const card = element("article", "");
      if (item.line) card.dataset.line = item.line;
      const save = (value, skip = false) => update({action:"resolve", id:item.id, value, skip});
      card.append(element("h3", groupName(item.group)), element("p", saved ? "Using " + (item.selected || "no claim") :
        item.conflict ? "Which version is accurate?" : "Include this fact?"));
      if (item.previous != null) card.append(element("p", "Previously chosen · " + (item.previous || "Skip")));
      for (const option of item.options) {
        const line = element("div", "");
        line.className = "source-row";
        const copy = element("div", "");
        copy.append(element("small", option.source), element("div", option.value));
        line.append(copy, button("Use this", () => save(option.value)));
        card.append(line);
      }
      const edit = element("div", "");
      edit.className = "source-row";
      const input = element("input", "");
      input.placeholder = "Write a correction";
      input.setAttribute("aria-label", "Write a correction");
      input.maxLength = 500;
      edit.append(input, button("Save correction", () => save(input.value)), button("Skip", () => save("", true)));
      card.append(edit);
      if (item.paired) card.append(button("Separate claims", () => update({action:"unpair", id:item.id})));
      if (saved) card.append(button("Undo decision", () => update({action:"undo", id:item.id})));
      el(saved ? "decisions" : "review-list").append(card);
    }
  }

  async function start() {
    if (local) {
      const state = await api("/api/state");
      token = state.token;
      el("source-file").hidden = false;
      el("saved-reference").hidden = !state.references.length;
      for (const ref of state.references) fields.reference.add(new Option(ref.name, ref.id));
      fields.file.onchange = async () => {
        try {
          const file = await encode(fields.file.files[0]);
          if (!file) return;
          fields.content.value = (await api("/api/extract", {file})).content;
          fields.label.value = file.name;
        } catch (error) { status(error.message); }
      };
      fields.reference.onchange = async () => {
        try {
          if (!fields.reference.value) return;
          fields.content.value = (await request({action:"reference", id:fields.reference.value})).content;
          fields.kind.value = "Resume";
          fields.label.value = fields.reference.selectedOptions[0].text;
        } catch (error) { status(error.message); }
      };
    }
    render(await request({action:"review"}));
    const line = Number(new URLSearchParams(location.search).get("line"));
    const card = el("decisions").querySelector('[data-line="' + line + '"]');
    if (card) {
      card.closest("details").open = true;
      card.querySelector("input").focus();
    }
  }
  start().catch(error => status(error.message));
  document.addEventListener("career-saved", () => update({action:"review"}));
})();
