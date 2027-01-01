(function () {
  var STORAGE_KEY = "gzgk_disclaimer_accepted_v";
  var overlay = document.getElementById("disclaimerOverlay");
  if (!overlay) {
    return;
  }

  var version = overlay.getAttribute("data-disclaimer-version") || "";
  var modalTitle = document.getElementById("disclaimerTitle");
  var exitScreen = document.getElementById("disclaimerExitScreen");
  var exitTitle = document.getElementById("disclaimerExitTitle");
  var checkbox = document.getElementById("disclaimerConsentCheckbox");
  var consentLabel = document.getElementById("disclaimerConsentLabel");
  var btnAgree = document.getElementById("disclaimerBtnAgree");
  var btnDecline = document.getElementById("disclaimerBtnDecline");
  var btnBack = document.getElementById("disclaimerBtnBack");
  var mainEl = document.querySelector("main.container");
  var shellNodes = document.querySelectorAll(
    "header.topbar, .ops-subnav, main.container, footer.site-footer, nav.mobile-tabbar"
  );
  var lastFocusedBeforeModal = null;

  function focusSafely(el) {
    if (!el || typeof el.focus !== "function") {
      return;
    }
    try {
      el.focus({ preventScroll: true });
    } catch (err) {
      el.focus();
    }
  }

  function setShellBlocked(blocked) {
    for (var i = 0; i < shellNodes.length; i++) {
      var node = shellNodes[i];
      if (blocked) {
        node.setAttribute("aria-hidden", "true");
        node.setAttribute("inert", "");
      } else {
        node.removeAttribute("aria-hidden");
        node.removeAttribute("inert");
      }
    }
  }

  function isAccepted() {
    if (!version) {
      return false;
    }
    try {
      return window.sessionStorage.getItem(STORAGE_KEY) === version;
    } catch (err) {
      return false;
    }
  }

  function markAccepted() {
    if (!version) {
      return;
    }
    try {
      window.sessionStorage.setItem(STORAGE_KEY, version);
    } catch (err) {
      // 某些隐私模式禁用 sessionStorage 时退化为当前页面内存生效
    }
  }

  function clearAccepted() {
    try {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } catch (err) {
      // 忽略存储异常
    }
  }

  function resetConsentUI() {
    if (checkbox) {
      checkbox.checked = false;
    }
    if (btnAgree) {
      btnAgree.disabled = true;
    }
    if (consentLabel) {
      consentLabel.classList.remove("checked");
    }
  }

  function getActiveDialog() {
    if (
      !document.documentElement.classList.contains("disclaimer-accepted") &&
      overlay.classList.contains("visible")
    ) {
      return overlay;
    }
    if (exitScreen && !exitScreen.hidden && exitScreen.classList.contains("visible")) {
      return exitScreen;
    }
    return null;
  }

  function getFocusableElements(container) {
    var selectors =
      'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])';
    var candidates = container.querySelectorAll(selectors);
    var result = [];
    for (var i = 0; i < candidates.length; i++) {
      var el = candidates[i];
      if (!el.hidden && el.offsetParent !== null) {
        result.push(el);
      }
    }
    return result;
  }

  function trapTabKey(event, dialog) {
    var focusables = getFocusableElements(dialog);
    if (!focusables.length) {
      event.preventDefault();
      return;
    }
    var first = focusables[0];
    var last = focusables[focusables.length - 1];
    var active = document.activeElement;
    if (!dialog.contains(active)) {
      event.preventDefault();
      focusSafely(event.shiftKey ? last : first);
    } else if (event.shiftKey && (active === first || active.getAttribute("tabindex") === "-1")) {
      event.preventDefault();
      focusSafely(last);
    } else if (!event.shiftKey && active === last) {
      event.preventDefault();
      focusSafely(first);
    }
  }

  function showModal(resetCheckbox) {
    var currentActive = document.activeElement;
    if (
      !lastFocusedBeforeModal &&
      currentActive &&
      currentActive !== document.body &&
      !overlay.contains(currentActive) &&
      !(exitScreen && exitScreen.contains(currentActive))
    ) {
      lastFocusedBeforeModal = currentActive;
    }
    if (resetCheckbox) {
      resetConsentUI();
    }
    document.documentElement.classList.remove("disclaimer-accepted");
    document.documentElement.classList.add("disclaimer-pending");
    if (exitScreen) {
      exitScreen.hidden = true;
      exitScreen.classList.remove("visible");
    }
    overlay.classList.add("visible");
    overlay.removeAttribute("hidden");
    document.body.classList.add("disclaimer-modal-open");
    setShellBlocked(true);
    focusSafely(modalTitle || overlay);
  }

  function acceptAndClose(restoreFocus) {
    document.documentElement.classList.add("disclaimer-accepted");
    document.documentElement.classList.remove("disclaimer-pending");
    overlay.classList.remove("visible");
    overlay.setAttribute("hidden", "");
    if (exitScreen) {
      exitScreen.hidden = true;
      exitScreen.classList.remove("visible");
    }
    document.body.classList.remove("disclaimer-modal-open");
    setShellBlocked(false);
    if (restoreFocus) {
      if (lastFocusedBeforeModal && typeof lastFocusedBeforeModal.focus === "function") {
        focusSafely(lastFocusedBeforeModal);
        lastFocusedBeforeModal = null;
      } else if (mainEl) {
        if (!mainEl.hasAttribute("tabindex")) {
          mainEl.setAttribute("tabindex", "-1");
        }
        focusSafely(mainEl);
      }
    }
  }

  function showExitScreen() {
    clearAccepted();
    document.documentElement.classList.remove("disclaimer-accepted");
    document.documentElement.classList.add("disclaimer-pending");
    overlay.classList.remove("visible");
    overlay.setAttribute("hidden", "");
    if (exitScreen) {
      exitScreen.hidden = false;
      exitScreen.classList.add("visible");
    }
    document.body.classList.add("disclaimer-modal-open");
    setShellBlocked(true);
    focusSafely(exitTitle || btnBack);
  }

  if (checkbox && btnAgree && consentLabel) {
    checkbox.addEventListener("change", function () {
      btnAgree.disabled = !checkbox.checked;
      consentLabel.classList.toggle("checked", checkbox.checked);
    });
  }

  if (btnAgree) {
    btnAgree.addEventListener("click", function () {
      if (!checkbox || !checkbox.checked) {
        return;
      }
      markAccepted();
      acceptAndClose(true);
    });
  }

  if (btnDecline) {
    btnDecline.addEventListener("click", function () {
      showExitScreen();
    });
  }

  if (btnBack) {
    btnBack.addEventListener("click", function () {
      showModal(true);
    });
  }

  // 在捕获阶段拦截 Esc 键并提供 Tab/Shift+Tab 焦点陷阱兜底
  document.addEventListener(
    "keydown",
    function (event) {
      var activeDialog = getActiveDialog();
      if (!activeDialog) {
        return;
      }
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
      } else if (event.key === "Tab") {
        trapTabKey(event, activeDialog);
      }
    },
    true
  );

  // 防止点击遮罩关闭强制弹窗（无关闭行为）
  overlay.addEventListener("click", function (event) {
    if (event.target === overlay) {
      event.stopPropagation();
    }
  });

  // 浏览器前进/后退命中 bfcache 时重新同步会话状态
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) {
      return;
    }
    if (isAccepted()) {
      acceptAndClose(false);
    } else if (!exitScreen || exitScreen.hidden) {
      showModal(true);
    }
  });

  if (isAccepted()) {
    acceptAndClose(false);
  } else {
    showModal(true);
  }
})();
