/* The dialogs the window opens: the login (main/login_diag.py), the battle setup
   (main/team_selection.py), QMessageBox, and the file picker that stands in for the
   QFileDialog of "Load".  They are Qt's own windows, so they keep the system's colours
   (dialogs.css).  A dialog is a promise of what it was closed with; null means cancelled. */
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
  var MODES = ['file', 'paste', 'preset', 'random'];
  var TAB_TITLES = ['从文件导入', '粘贴 Showdown 文本', '预置队伍', '随机队伍'];
  // QSettings('Pokemon_Battle_Env', 'battle setup'): the last choice, in the browser
  var SETTINGS = 'Pokemon_Battle_Env/battle setup/';

  function el(tag, className, parent) {
    var e = root.document.createElement(tag);
    if (className) e.className = className;
    if (parent) parent.appendChild(e);
    return e;
  }

  function setting(key) {
    try {
      var text = root.localStorage.getItem(SETTINGS + key);
      return text === null ? '' : root.JSON.parse(text);
    } catch (e) {
      return '';
    }
  }

  function remember_setting(key, value) {
    try {
      root.localStorage.setItem(SETTINGS + key, root.JSON.stringify(value));
    } catch (e) {
      // a browser that keeps no storage: the next dialog starts from the defaults
    }
  }

  // ---- one modal dialog over the window ---------------------------------------------------

  var openDialogs = [];

  function open(title, build) {
    return new root.Promise(function (resolve) {
      var doc = root.document, host = doc.getElementById('modal-root');
      var wrap = el('div', 'dialog-wrap');
      var box = el('div', 'dialog', wrap);
      var bar = el('div', 'dialog-title', box);
      var caption = el('span', '', bar);
      caption.textContent = title;
      var cross = el('button', 'close', bar);
      cross.textContent = '✕';
      var body = el('div', 'dialog-body', box);
      var dialog = {body: body, box: box, on_escape: null, on_enter: null};

      function finish(result) {
        if (wrap.parentNode !== host) return;
        host.removeChild(wrap);
        openDialogs.pop();
        if (!openDialogs.length) host.classList.add('hidden');
        doc.removeEventListener('keydown', on_key, true);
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
    ok.textContent = ok_text;
    var cancel = el('button', 'q-button', row);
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

  // ---- the file picker of "Load" -----------------------------------------------------------

  function open_file() {
    return open('Load battle replay', function (body, dialog) {
      var line = el('div', 'q-row', body);
      line.textContent = 'Pokemon battle replay (*.pkl)';
      var input = el('input', 'q-file-input', body);
      input.type = 'file';
      input.accept = '.pkl';
      var row = el('div', 'q-buttons', body);
      var ok = el('button', 'q-button default', row);
      ok.textContent = 'Open';
      ok.onclick = function () {
        if (input.files.length) dialog.finish(input.files[0]);
      };
      var cancel = el('button', 'q-button', row);
      cancel.textContent = 'Cancel';
      cancel.onclick = function () { dialog.finish(null); };
      input.onchange = function () { ok.focus(); };
      dialog.on_enter = ok.onclick;
    });
  }

  // ---- the login dialog: LoginDialog -------------------------------------------------------

  function login() {
    return open('用户登录', function (body, dialog) {
      var config = PBE.config;
      var username = field(body, '用户名:', 'text', '');
      var password = field(body, '密码:', 'password', '');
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
          dialog.finish({username: username.value.trim(), password: password.value,
                         host: host.value.trim() || '127.0.0.1', port: typedPort()});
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

  // ---- the battle setup: TeamSelectionDialog -----------------------------------------------

  function team_setup(options) {
    var choose_opponent = !!options.choose_opponent;
    var config = PBE.config;
    return open(choose_opponent ? '对战设置' : '选择队伍', function (body, dialog) {
      dialog.box.classList.add('setup');
      var levels = config.ai_levels, tiers = config.tiers;

      // the tier of the battle: the presets on offer, a random team and the computer's team
      // all come from it
      var tier_row = el('div', 'q-row', body);
      var tier_label = el('label', '', tier_row);
      tier_label.textContent = '分级:';
      var tier_combo = el('div', 'q-combo snug tier', tier_row);
      var tier = el('select', '', tier_combo);
      tiers.forEach(function (one) {
        var option = el('option', '', tier);
        option.value = one.name;
        option.textContent = one.label;
      });
      tier.title = '这一局双方的队伍都来自这个分级：预置队伍只列出它的，电脑对手和随机队伍也从里面抽。';

      // how strong the computer is: only in the mode that has a computer opponent
      var opponent = null;
      if (choose_opponent) {
        var top = el('div', 'q-row', body);
        var label = el('label', '', top);
        label.textContent = '对手强度:';
        var combo = el('div', 'q-combo q-grow opponent', top);
        opponent = el('select', '', combo);
        levels.forEach(function (level) {
          var option = el('option', '', opponent);
          option.value = level;
          option.textContent = config.ai_labels[level] || level;
        });
        combo.title = '对接下来这一局的电脑对手生效。';
      }

      // where the team comes from: one page per way
      var tabbar = el('div', 'q-tabbar', body);
      var panes = el('div', 'q-panes', body);
      var tabs = {}, pages = {};
      MODES.forEach(function (mode, index) {
        tabs[mode] = el('button', 'q-tab', tabbar);
        tabs[mode].textContent = TAB_TITLES[index];
        tabs[mode].onclick = function () { choose(mode); };
        pages[mode] = el('div', 'q-page' + (mode === 'file' ? ' q-file' : ''), panes);
      });

      var browse = el('button', 'q-button', pages.file);
      browse.textContent = '浏览…';
      browse.onclick = browse_file;
      var file_label = el('div', 'q-name', pages.file);
      var file_input = el('input', 'hidden', pages.file);
      file_input.type = 'file';
      file_input.accept = '.txt,text/plain';
      file_input.onchange = read_chosen_file;

      var paste = el('textarea', 'q-text', pages.paste);
      paste.placeholder = '把 Showdown 导出的队伍文本粘贴到这里（Ctrl+V，或用右边的按钮）';
      paste.spellcheck = false;
      var paste_row = el('div', 'q-paste-row', pages.paste);
      var paste_note = el('span', 'q-note', paste_row);
      paste_note.textContent = '联机时队伍会原样发给服务器。';
      var paste_button = el('button', 'q-button', paste_row);
      paste_button.textContent = '粘贴剪贴板';
      paste_button.onclick = paste_clipboard;

      var preset_row = el('div', 'q-row', pages.preset);
      var preset_label = el('label', '', preset_row);
      preset_label.textContent = '预置编号:';
      var preset_combo = el('div', 'q-combo q-grow', preset_row);
      var preset = el('select', '', preset_combo);      // what it lists depends on the tier (fill_presets)
      preset.onchange = on_mode_change;

      var random_note = el('div', 'q-note', pages.random);
      random_note.textContent = random_note_text();
      tier.onchange = on_tier_change;

      var group = el('div', 'q-group', body);
      var group_title = el('span', 'q-group-title', group);
      group_title.textContent = '队伍预览（解析校验）';
      var preview = el('textarea', 'q-preview', group);
      preview.readOnly = true;
      preview.spellcheck = false;
      preview.tabIndex = -1;

      var buttons = button_row(body, choose_opponent ? '开始对战' : '确定',
                                function () { dialog.finish(null); });
      var ok = buttons.ok;
      ok.onclick = on_ok;
      dialog.on_enter = function () { if (root.document.activeElement !== paste) on_ok(); };

      var file_name = null, file_text = null, shown = 0, timer = null;

      function choose(mode) {
        // Show the tab of mode ('file', 'paste', 'preset' or 'random').
        for (var i = 0; i < MODES.length; i++) {
          tabs[MODES[i]].classList.toggle('on', MODES[i] === mode);
          pages[MODES[i]].classList.toggle('on', MODES[i] === mode);
        }
        on_mode_change();
      }
      function mode() {
        return MODES.filter(function (m) { return tabs[m].classList.contains('on'); })[0];
      }
      // ---- the tier -------------------------------------------------------------
      function tier_of(name) {
        for (var i = 0; i < tiers.length; i++) if (tiers[i].name === name) return tiers[i];
        return tiers[0];
      }
      function random_note_text() {
        return '每局从 ' + tier_of(tier.value).label + ' 分级的预置队伍里随机抽一套。';
      }
      // List the presets of the chosen tier, `keep` (a preset id) selected when it is one of them.
      function fill_presets(keep) {
        var ids = tier_of(tier.value).presets, i, option;
        while (preset.firstChild) preset.removeChild(preset.firstChild);
        for (i = 0; i < ids.length; i++) {
          option = el('option', '', preset);
          option.value = String(ids[i]);
          option.textContent = '#' + ids[i];
        }
        if (!ids.length) {
          option = el('option', '', preset);
          option.textContent = '(无预置文件)';
        }
        preset.disabled = !ids.length;
        preset.selectedIndex = ids.indexOf(keep) >= 0 ? ids.indexOf(keep) : 0;
      }
      // Another tier: its presets are listed, the one chosen so far kept when it is one of them.
      function on_tier_change() {
        fill_presets(preset.disabled ? null : Number(preset.value));
        random_note.textContent = random_note_text();
        on_mode_change();
      }
      // the tier preset `id` belongs to, null when none lists it
      function preset_tier(id) {
        for (var i = 0; i < tiers.length; i++) if (tiers[i].presets.indexOf(id) >= 0) return tiers[i].name;
        return null;
      }
      // The Showdown text of the team chosen in mode, or [null, why there is none].
      function team_text(which) {
        if (which === 'file') {
          if (!file_name) return [null, '请先选择文件'];
          return [file_text, null];
        }
        if (which === 'paste') return [paste.value, null];
        if (which === 'preset') {
          if (!tier_of(tier.value).presets.length) return [null, '没有可用的预置队伍'];
          return [null, null];                      // read on the server: team/<id>
        }
        return [null, null];
      }
      // Parse text on the server and show what the engine would load, or why it cannot.
      function show_parse_preview(text) {
        shown += 1;
        var ticket = shown;
        if (!text || !text.trim()) {
          preview.placeholder = '还没有队伍文本。';
          preview.value = '';
          return;
        }
        PBE.api.team_preview({mode: 'text', text: text}).then(function (result) {
          if (ticket !== shown) return;             // a newer text was asked for meanwhile
          if (!result.ok) {
            preview.value = '解析失败:\n' + result.error;
            return;
          }
          preview.value = result.body.text;
          if (result.body.placeholder) preview.placeholder = result.body.placeholder;
        });
      }
      function on_mode_change() {
        var which = mode();
        if (which === 'random') {
          preview.placeholder = '随机模式无预览。';
          preview.value = '';
        } else if (which === 'paste') {
          show_parse_preview(paste.value);
        } else {
          var found = team_text(which), text = found[0], problem = found[1];
          if (problem !== null) {
            preview.placeholder = problem;
            preview.value = '';
          } else if (which === 'preset') {
            shown += 1;
            var ticket = shown;
            PBE.api.team_preview({mode: 'preset', preset: Number(preset.value)}).then(function (result) {
              if (ticket !== shown) return;
              preview.value = result.ok ? result.body.text : '读取失败:\n' + result.error;
            });
          } else {
            show_parse_preview(text);
          }
        }
      }
      paste.oninput = function () {
        if (mode() !== 'paste') return;
        if (timer) root.clearTimeout(timer);
        timer = root.setTimeout(function () { timer = null; on_mode_change(); }, 150);
      };
      function browse_file() {
        file_input.click();
      }
      function read_chosen_file() {
        var file = file_input.files[0];
        if (!file) return;
        var reader = new root.FileReader();
        reader.onload = function () {
          file_name = file.name;
          file_text = String(reader.result);
          file_label.textContent = file.name;
          on_mode_change();                       // shows what the file holds, or why it cannot be read
        };
        reader.readAsText(file);
      }
      function paste_clipboard() {
        var board = root.navigator.clipboard;
        if (!board || !board.readText) {
          paste_note.textContent = '这个浏览器不开放剪贴板读取：请直接 Ctrl+V 粘贴。';
          return;
        }
        board.readText().then(function (text) {
          if (text.trim()) paste.value = text;
        }, function () {
          paste_note.textContent = '这个浏览器不开放剪贴板读取：请直接 Ctrl+V 粘贴。';
        });
      }
      function on_ok() {
        var which = mode(), game_tier = tier.value, team, level, request;
        ok.disabled = true;
        root.Promise.resolve().then(function () {
          if (which === 'random') return null;
          var found = team_text(which), problem = found[1];
          if (problem !== null) return problem;
          request = which === 'preset' ? {mode: 'preset', preset: Number(preset.value)}
            : {mode: 'text', text: found[0]};
          return PBE.api.team_check(request).then(function (result) {
            return result.ok ? result.body.problem : result.error;   // raises on anything the engine cannot load
          });
        }).then(function (problem) {
          ok.disabled = false;
          if (problem !== null) {
            warning('队伍', problem);
            return;
          }
          if (which === 'random') {
            team = new PBE.TeamChoice({mode: 'random', tier: game_tier});
          } else if (which === 'preset') {
            team = new PBE.TeamChoice({mode: 'preset', preset_id: Number(preset.value), tier: game_tier});
          } else {
            team = new PBE.TeamChoice({mode: 'text', showdown_text: team_text(which)[0], tier: game_tier});
          }
          level = opponent ? opponent.value : null;
          remember(which, team, level);
          dialog.finish({team: team, ai_level: level});
        });
      }
      // Keep where the team came from (mode is the dialog's: a file and pasted text are
      // both a 'text' team to the engine, but come back as what was used).
      function remember(which, team, level) {
        remember_setting('team/mode', which);
        remember_setting('team/tier', team.tier || '');
        remember_setting('team/preset', team.preset_id !== null ? team.preset_id : '');
        remember_setting('team/file', file_name ? {name: file_name, text: file_text} : '');
        remember_setting('team/pasted', paste.value);
        if (level !== null) remember_setting('opponent/level', level);
      }
      (function restore() {
        // the tier comes first: the presets on offer depend on it
        var kept_preset = setting('team/preset'), names = tiers.map(function (one) { return one.name; });
        var wanted = kept_preset !== '' && kept_preset !== null ? Number(kept_preset) : null;
        var last_tier = setting('team/tier');
        if (names.indexOf(last_tier) < 0 && wanted !== null && preset_tier(wanted)) {
          last_tier = preset_tier(wanted);       // kept from before there were tiers: the last preset's
        }
        tier.selectedIndex = names.indexOf(last_tier) >= 0 ? names.indexOf(last_tier) : 0;
        fill_presets(wanted);
        var last = setting('team/mode');
        if (MODES.indexOf(last) < 0) last = preset.disabled ? 'random' : 'preset';
        var kept = setting('team/file');
        if (kept && kept.name) {
          file_name = kept.name;
          file_text = kept.text;
          file_label.textContent = kept.name;
        }
        var pasted = setting('team/pasted');
        if (pasted) paste.value = pasted;
        if (opponent) {
          var level = setting('opponent/level');
          var index = levels.indexOf(level);
          if (index < 0) index = levels.indexOf('genius');
          opponent.selectedIndex = Math.max(index, 0);
        }
        choose(last);
        ok.focus();
      })();
    });
  }

  PBE.dialogs = {
    question: question, warning: warning, critical: critical,
    login: login, team_setup: team_setup, open_file: open_file,
  };
})(typeof window !== 'undefined' ? window : globalThis);
