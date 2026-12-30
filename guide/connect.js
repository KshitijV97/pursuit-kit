(function () {
  "use strict";

  var config = window.PURSUIT_GUIDE_CONFIG;
  if (!config || !Array.isArray(config.workspaces)) return;

  var workspaces = {};
  config.workspaces.forEach(function (workspace) {
    if (workspace && typeof workspace.id === "string" && typeof workspace.origin === "string") {
      workspaces[workspace.id] = workspace;
    }
  });

  var root = document.getElementById("guide");
  var radios = Array.prototype.slice.call(document.querySelectorAll('input[name="workspace"]'));
  var panels = Array.prototype.slice.call(document.querySelectorAll("[data-workspace-panel]"));
  var connectButton = document.getElementById("connect-button");
  var retryButton = document.getElementById("retry-button");
  var status = document.getElementById("readiness-status");
  var message = document.getElementById("readiness-message");
  var hint = document.getElementById("readiness-hint");
  if (!root || !radios.length || !status || !message || !hint) return;

  var MAX_ATTEMPTS = 3;
  var DEADLINE_MS = 75000;
  var STARTING_HINT_MS = 2000;
  var REQUEST_TIMEOUT_MS = 15000;
  var MAX_RETRY_AFTER_MS = 10000;
  var IDLE_TEXT = "Choose a workspace or select Connect to check whether it is awake.";

  var state = {
    generation: 0,
    workspaceId: null,
    phase: "idle",
    controller: null,
    hintTimer: 0
  };

  function selectedRadio() {
    for (var i = 0; i < radios.length; i += 1) {
      if (radios[i].checked) return radios[i];
    }
    return radios[0];
  }

  function setStatus(phase, text) {
    state.phase = phase;
    root.dataset.state = phase;
    status.dataset.state = phase;
    message.textContent = text;
  }

  function clearHintTimer() {
    if (state.hintTimer) {
      window.clearTimeout(state.hintTimer);
      state.hintTimer = 0;
    }
  }

  function cancelSequence() {
    state.generation += 1;
    if (state.controller) {
      state.controller.abort();
      state.controller = null;
    }
    clearHintTimer();
  }

  function parseRetryAfter(value) {
    if (!value) return null;
    var trimmed = String(value).trim();
    if (/^\d+$/.test(trimmed)) {
      var seconds = Number(trimmed);
      if (Number.isFinite(seconds) && seconds >= 0) return Math.min(seconds * 1000, 24 * 3600 * 1000);
      return null;
    }
    var date = Date.parse(trimmed);
    if (!Number.isNaN(date)) return Math.max(0, date - Date.now());
    return null;
  }

  function wait(ms, signal) {
    return new Promise(function (resolve, reject) {
      if (signal.aborted) {
        reject(new DOMException("Aborted", "AbortError"));
        return;
      }
      var timer = window.setTimeout(function () {
        signal.removeEventListener("abort", onAbort);
        resolve();
      }, ms);
      function onAbort() {
        window.clearTimeout(timer);
        reject(new DOMException("Aborted", "AbortError"));
      }
      signal.addEventListener("abort", onAbort, { once: true });
    });
  }

  async function probe(workspace, sequenceSignal, remainingMs) {
    var attempt = new AbortController();
    var timedOut = false;
    function onSequenceAbort() { attempt.abort(); }
    if (sequenceSignal.aborted) {
      attempt.abort();
    } else {
      sequenceSignal.addEventListener("abort", onSequenceAbort, { once: true });
    }
    var timeoutMs = Math.max(1, Math.min(REQUEST_TIMEOUT_MS, remainingMs));
    var timeoutTimer = window.setTimeout(function () {
      timedOut = true;
      attempt.abort();
    }, timeoutMs);
    try {
      var response = await fetch(workspace.origin + "/readyz", {
        method: "GET",
        credentials: "omit",
        referrerPolicy: "no-referrer",
        cache: "no-store",
        redirect: "manual",
        signal: attempt.signal
      });
      if (sequenceSignal.aborted) return { kind: "cancelled" };
      if (response.type === "opaqueredirect" || response.status === 0 ||
          [301, 302, 303, 307, 308].indexOf(response.status) !== -1) {
        return { kind: "stop", reason: "redirect" };
      }
      var retryAfterMs = parseRetryAfter(response.headers.get("retry-after"));
      if (response.status === 200) {
        var type = (response.headers.get("content-type") || "").split(";")[0].trim().toLowerCase();
        if (type !== "application/json") return { kind: "stop", reason: "invalid" };
        var data;
        try {
          data = await response.json();
        } catch (error) {
          return { kind: "stop", reason: "invalid" };
        }
        if (data && typeof data === "object" && !Array.isArray(data) &&
            Object.keys(data).length === 1 && data.status === "ready") {
          return { kind: "ready" };
        }
        return { kind: "stop", reason: "invalid" };
      }
      if (response.status === 503 || response.status === 408 || response.status === 429 ||
          response.status >= 500) {
        if (retryAfterMs !== null && retryAfterMs > MAX_RETRY_AFTER_MS) {
          return { kind: "stop", reason: "retry-after" };
        }
        return { kind: "retry", retryAfterMs: retryAfterMs };
      }
      return { kind: "stop", reason: "status" };
    } catch (error) {
      if (sequenceSignal.aborted) return { kind: "cancelled" };
      if (timedOut) return { kind: "retry", retryAfterMs: null };
      return { kind: "retry", retryAfterMs: null };
    } finally {
      window.clearTimeout(timeoutTimer);
      sequenceSignal.removeEventListener("abort", onSequenceAbort);
    }
  }

  function finish(generation, workspace, phase) {
    if (generation !== state.generation) return;
    state.controller = null;
    clearHintTimer();
    hint.hidden = true;
    retryButton.hidden = phase !== "unavailable";
    if (phase === "ready") {
      setStatus("ready", workspace.host + " is ready. Continue in your AI client.");
    } else {
      setStatus("unavailable", workspace.host + " is not ready yet. Retry or connect directly from your AI client.");
    }
  }

  async function runSequence(generation, workspace, controller) {
    var deadline = performance.now() + DEADLINE_MS;
    var attempt = 0;
    while (attempt < MAX_ATTEMPTS) {
      if (generation !== state.generation) return;
      var remaining = deadline - performance.now();
      if (remaining <= 0) break;
      attempt += 1;
      var result = await probe(workspace, controller.signal, remaining);
      if (generation !== state.generation || result.kind === "cancelled") return;
      if (result.kind === "ready") {
        finish(generation, workspace, "ready");
        return;
      }
      if (result.kind === "stop" || attempt >= MAX_ATTEMPTS) break;
      var left = deadline - performance.now();
      if (left <= 0) break;
      var delayMs;
      if (result.retryAfterMs !== null) {
        if (result.retryAfterMs > MAX_RETRY_AFTER_MS || result.retryAfterMs >= left) break;
        delayMs = result.retryAfterMs;
      } else {
        delayMs = 1200 * Math.pow(2, attempt - 1) + Math.floor(Math.random() * 400);
      }
      if (delayMs >= left) break;
      try {
        await wait(delayMs, controller.signal);
      } catch (error) {
        return;
      }
      if (generation !== state.generation) return;
    }
    finish(generation, workspace, "unavailable");
  }

  function startSequence() {
    var radio = selectedRadio();
    if (!radio) return;
    var workspace = workspaces[radio.value];
    if (!workspace) return;
    cancelSequence();
    var generation = state.generation;
    state.workspaceId = workspace.id;
    retryButton.hidden = true;
    hint.hidden = true;
    hint.textContent = "Starting your workspace. You can copy the setup steps now.";
    setStatus("checking", "Checking whether " + workspace.host + " is ready…");
    state.hintTimer = window.setTimeout(function () {
      if (generation === state.generation && state.phase === "checking") {
        hint.hidden = false;
      }
    }, STARTING_HINT_MS);
    var controller = new AbortController();
    state.controller = controller;
    runSequence(generation, workspace, controller).catch(function () {
      finish(generation, workspace, "unavailable");
    });
  }

  function showWorkspace(id, start) {
    if (!workspaces[id]) return;
    state.workspaceId = id;
    panels.forEach(function (panel) {
      panel.hidden = panel.dataset.workspacePanel !== id;
    });
    if (start) {
      startSequence();
      return;
    }
    cancelSequence();
    hint.hidden = true;
    retryButton.hidden = true;
    setStatus("idle", IDLE_TEXT);
  }

  radios.forEach(function (radio) {
    radio.addEventListener("change", function () {
      if (radio.checked) showWorkspace(radio.value, true);
    });
  });

  if (connectButton) {
    connectButton.addEventListener("click", function () {
      var radio = selectedRadio();
      if (!radio) return;
      if (state.phase === "checking" && state.workspaceId === radio.value) return;
      if (state.workspaceId !== radio.value) {
        showWorkspace(radio.value, true);
      } else {
        startSequence();
      }
    });
  }

  if (retryButton) {
    retryButton.addEventListener("click", function () {
      if (state.phase === "checking") return;
      startSequence();
    });
  }

  Array.prototype.slice.call(document.querySelectorAll("[data-copy-target]")).forEach(function (button) {
    var target = document.getElementById(button.dataset.copyTarget);
    var box = button.closest(".endpoint-box");
    var copyStatus = box ? box.querySelector(".copy-status") : null;
    button.addEventListener("click", async function () {
      if (!target) return;
      try {
        if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
          throw new Error("Clipboard unavailable");
        }
        await navigator.clipboard.writeText(target.textContent.trim());
        if (copyStatus) {
          copyStatus.textContent = "Server address copied.";
          copyStatus.classList.remove("error");
        }
      } catch (error) {
        if (copyStatus) {
          copyStatus.textContent = "Copy failed. Select the server address and copy it manually.";
          copyStatus.classList.add("error");
        }
      }
    });
  });

  window.addEventListener("pagehide", function () {
    cancelSequence();
    state.phase = "idle";
  });

  var initial = selectedRadio();
  if (initial) {
    showWorkspace(initial.value, false);
  } else {
    showWorkspace(Object.keys(workspaces)[0] || "", false);
  }
})();
