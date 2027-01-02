/* The dialogs the window opens: the login (ui/dialogs/login_diag.py), QMessageBox, and the file
   picker that stands in for the QFileDialog that opens a replay.  They are Qt's own windows, so they
   keep the system's colours (dialogs.css).  The battle setup (ui/dialogs/team_selection.py) is
   drawn after its own design and is in setup.js.  A dialog is a promise of what it was
   closed with; null means cancelled. */
(function (root) {
  'use strict';
  var PBE = root.PBE, U = PBE.util;

  var ICONS = {
    question: '<svg viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="#2a82d8"/>' +
      '<text x="16" y="23.5" text-anchor="middle" font-family="Segoe UI, Arial, sans-serif" font-size="19" font-weight="700" fill="#fff">?</text></svg>',
    warning: '<svg viewBox="0 0 32 32"><path d="M16 3 30 28H2Z" fill="#f8d34a" stroke="#a98100" stroke-width="1"/>' +
      '<rect x="14.7" y="11" width="2.6" height="9" fill="#1a1a1a"/><rect x="14.7" y="23" width="2.6" height="2.8" fill="#1a1a1a"/></svg>',
    critical: '<svg viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="#e0463c"/>' +
      '<path d="M10.5 10.5 21.5 21.5M21.5 10.5 10.5 21.5" stroke="#fff" stroke-width="3"/></svg>',
    information: '<svg viewBox="0 0 32 32"><circle cx="16" cy="16" r="14" fill="#2a82d8"/>' +
      '<rect x="14.7" y="13" width="2.6" height="10" fill="#fff"/><rect x="14.7" y="8.4" width="2.6" height="2.8" fill="#fff"/></svg>',
  };

  function el(tag, className, parent) {
    var e = root.document.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }

  // ---- one modal dialog over the window ---------------------------------------------------

  var openDialogs = [];

  // A dialog of `title` whose content `build(body, dialog)` makes; `dialog` is {body, box, wrap,
  // finish, on_escape, on_enter}.  It resolves to what the dialog was closed with.
  function open(title, build) {
    return new root.Promise(function (resolve) {
      var doc = root.document, host = doc.getElementById('modal-root');
      var wrap = el('div', 'dialog-wrap');
      var box = el('div', 'dialog', wrap);
      var bar = el('div', 'dialog-title', box);
      var caption = el('span', '', bar);
      caption.textContent = title;
      var cross = el('button', 'close', bar);
      cross.type = 'button';
      cross.textContent = '✕';
      cross.setAttribute('aria-label', '关闭');
      var body = el('div', 'dialog-body', box);
      var dialog = {body: body, box: box, wrap: wrap, on_escape: null, on_enter: null};

      // On a phone the keyboard takes the lower part of the screen while a field has the
      // focus: the dialog is kept in what is left of the screen (the visual viewport), so that
      // the field stays in sight above the keyboard and its own scrolling reaches everything.
      function fit_to_view() {
        var view = root.visualViewport;
        if (!view || view.height === root.innerHeight && !view.offsetTop) {
          wrap.style.top = wrap.style.height = '';
        } else {
          wrap.style.top = view.offsetTop + 'px';
          wrap.style.height = view.height + 'px';
        }
      }
      function field_focused() {
        // after the keyboard has come up: the field in the middle of what is left
        root.setTimeout(function () {
          var field = doc.activeElement;
          if (field && wrap.contains(field) && field.scrollIntoView) field.scrollIntoView({block: 'center'});
        }, 300);
      }
      var view = root.visualViewport;

      function finish(result) {
        if (wrap.parentNode !== host) return;
        host.removeChild(wrap);
        openDialogs.pop();
        if (!openDialogs.length) host.classList.add('hidden');
        doc.removeEventListener('keydown', on_key, true);
        wrap.removeEventListener('focusin', field_focused);
        if (view) {
          view.removeEventListener('resize', fit_to_view);
          view.removeEventListener('scroll', fit_to_view);
        }
        resolve(result);
      }
      function on_key(event) {
        if (openDialogs[openDialogs.length - 1] !== dialog) return;    // the one on top acts
        if (event.key === 'Escape') {
          event.preventDefault();
          dialog.on_escape();
        } else if (event.key === 'Enter' && event.target.tagName === 'INPUT' && dialog.on_enter) {
          event.preventDefault();
          dialog.on_enter();
        }
      }
      dialog.finish = finish;
      cross.onclick = function () { dialog.on_escape(); };
      dialog.on_escape = function () { finish(null); };
      build(body, dialog);
      host.classList.remove('hidden');
      host.appendChild(wrap);
      openDialogs.push(dialog);
      doc.addEventListener('keydown', on_key, true);
      if (view) {
        view.addEventListener('resize', fit_to_view);
        view.addEventListener('scroll', fit_to_view);
      }
      wrap.addEventListener('focusin', field_focused);
      fit_to_view();
    });
  }

  function field(body, caption, type, value) {
    var row = el('div', 'q-row', body);
    var label = el('label', '', row);
    label.textContent = caption;
    var input = el('input', 'q-edit', row);
    input.type = type;
    input.value = value;
    return input;
  }

  // the two buttons at the bottom right of a dialog: the primary one first, as Qt lays them out
  function button_row(body, ok_text, on_cancel) {
    var row = el('div', 'q-buttons', body);
    var ok = el('button', 'q-button default', row);
    ok.type = 'button';
    ok.textContent = ok_text;
    var cancel = el('button', 'q-button', row);
    cancel.type = 'button';
    cancel.textContent = '取消';
    cancel.onclick = on_cancel;
    return {ok: ok, cancel: cancel};
  }

  // ---- QMessageBox -------------------------------------------------------------------------

  function message_box(kind, title, text, buttons) {
    return open(title, function (body, dialog) {
      var line = el('div', 'q-message', body);
      var icon = el('span', 'q-icon', line);
      icon.innerHTML = ICONS[kind];
      var content = el('div', 'q-text', line);
      content.textContent = text;
      var row = el('div', 'q-buttons', body);
      var escape_to = null, focused = null;
      buttons.forEach(function (spec) {
        var button = el('button', 'q-button' + (spec.focus ? ' default' : ''), row);
        button.type = 'button';
        button.textContent = spec.text;
        button.onclick = function () { dialog.finish(spec.value); };
        if (spec.escape) escape_to = spec.value;
        if (spec.focus) focused = button;
      });
      dialog.on_escape = function () { dialog.finish(escape_to); };
      if (focused) focused.focus();
    });
  }

  // QMessageBox.question(title, text, Yes | No, No)
  function question(title, text) {
    return message_box('question', title, text, [
      {text: 'Yes', value: true},
      {text: 'No', value: false, focus: true, escape: true},
    ]);
  }

  function warning(title, text) {
    return message_box('warning', title, text, [{text: 'OK', value: true, focus: true, escape: true}]);
  }

  function critical(title, text) {
    return message_box('critical', title, text, [{text: 'OK', value: true, focus: true, escape: true}]);
  }

  // ---- the file picker of the replay (the lobby's row of it: lobby.js open_replay) --------------

  function open_file() {
    return open('Open battle replay', function (body, dialog) {
      var line = el('div', 'q-row', body);
      line.textContent = 'Pokemon battle replay (*.pbr, *.pbr.gz)';
      var input = el('input', 'q-file-input', body);
      input.type = 'file';
      // a file of the old format (.pkl) can be chosen: the page then says to convert it
      input.accept = '.pbr,.pbr.gz,.pkl';
      var row = el('div', 'q-buttons', body);
      var ok = el('button', 'q-button default', row);
      ok.type = 'button';
      ok.textContent = 'Open';
      ok.onclick = function () {
        if (input.files.length) dialog.finish(input.files[0]);
      };
      var cancel = el('button', 'q-button', row);
      cancel.type = 'button';
      cancel.textContent = 'Cancel';
      cancel.onclick = function () { dialog.finish(null); };
      input.onchange = function () { ok.focus(); };
      dialog.on_enter = ok.onclick;
    });
  }

  // ---- the login dialog: LoginDialog -------------------------------------------------------

  function login(options) {
    options = options || {};
    return open('用户登录', function (body, dialog) {
      var config = PBE.config, S = PBE.setup;
      var team_tier = options.team_tier || null;
      var show_tier = !!(team_tier && S && S.tierRank(team_tier, config) !== undefined);
      var match_select = null, tier_warn = null;

      if (show_tier) {
        var team_row = el('div', 'q-row', body);
        var team_label = el('label', '', team_row);
        team_label.textContent = '队伍分级:';
        var team_value = el('span', 'q-static', team_row);
        team_value.textContent = S.tierLabel(team_tier, config);

        var match_row = el('div', 'q-row', body);
        var match_label = el('label', '', match_row);
        match_label.textContent = '匹配分级:';
        match_select = el('select', 'q-edit', match_row);
        match_select.setAttribute('aria-label', '匹配分级');
        match_select.title = '联机排队的分级：低分级队伍可跨级挑战更高分级（不推荐），高分级队伍不可进低分级。';
        S.matchTierOptions(team_tier, config).forEach(function (item) {
          var one = el('option', '', match_select);
          one.value = item.name;
          one.textContent = item.text;
          one.disabled = !item.allowed;
        });
        var wanted = (options.match_tier && S.canPlayInTier(team_tier, options.match_tier, config))
          ? options.match_tier : team_tier;
        match_select.value = wanted;
        tier_warn = el('div', 'q-tier-warn', body);
        function update_tier_warn() {
          var text = S.tierMismatchNotice(team_tier, match_select.value, config);
          tier_warn.textContent = text;
          tier_warn.classList.toggle('show', !!text);
        }
        match_select.onchange = update_tier_warn;
        update_tier_warn();
      }

      var username = field(body, '用户名:', 'text', '');
      username.autocomplete = 'username';
      var password = field(body, '密码:', 'password', '');
      password.autocomplete = 'current-password';
      // The page is served by the game server itself: there is nowhere else to connect to.
      var host = field(body, '服务器 IP:', 'text', root.location.hostname || '127.0.0.1');
      var port = field(body, '端口:', 'text', String(config.game ? config.game.port : 12345));
      host.disabled = port.disabled = true;
      host.title = port.title = 'This page comes from the game server: its address is the one in the browser.';

      var error = el('div', 'q-error', body);
      var buttons = button_row(body, '确定', function () { dialog.finish(null); });
      buttons.ok.onclick = accept;
      dialog.on_enter = accept;
      username.focus();

      // 表单哪里填得不对；可以接受时是空的、不显示
      function problem() {
        var typed = port.value.trim() || '12345';
        if (!username.value.trim()) return {text: '用户名不能为空!', field: username};
        if (!/^[+-]?\d+$/.test(typed)) return {text: '端口必须是有效的整数!', field: port};
        var number = Number(typed);
        if (!(number >= 1 && number <= 65535)) return {text: '端口必须在 1～65535 之间!', field: port};
        // '$' separates the fields of the login line and '|TEAM|' ends the password
        if (username.value.indexOf('$') >= 0) return {text: '用户名不能包含 $ 字符!', field: username};
        if (password.value.indexOf('$') >= 0 || password.value.indexOf('|TEAM|') >= 0) {
          return {text: '密码不能包含 $ 或 |TEAM|!', field: password};
        }
        return null;
      }
      function accept() {
        var fault = problem();
        if (!fault) {
          var result = {username: username.value.trim(), password: password.value,
                        host: host.value.trim() || '127.0.0.1', port: typedPort()};
          if (match_select) result.match_tier = match_select.value;
          dialog.finish(result);
          return;
        }
        error.textContent = fault.text;
        error.classList.add('show');
        fault.field.focus();
        fault.field.select();
      }
      function typedPort() {
        return port.value.trim() || '12345';
      }
    });
  }

  PBE.dialogs = {
    open: open, el: el,
    question: question, warning: warning, critical: critical,
    login: login, team_setup: function (options) { return PBE.setup.team_setup(options); },
    open_file: open_file,
  };
})(typeof window !== 'undefined' ? window : globalThis);
