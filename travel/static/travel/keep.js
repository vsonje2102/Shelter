/* Sends expenses, and keeps on the phone what could not be sent: the answers and the photos, under the id of the person who
   wrote them (IndexedDB). They are sent by themselves once the same person is signed in and the network is back. The id of an
   expense is made on the phone, so one that did arrive is not saved a second time. Nothing is ever sent for another person.

   TravelKeep.deliver(record, token, progress) gives {state: "ok" | "refused" | "out" | "away", body: what the server said}. */
(function () {
  "use strict";

  var words = (document.getElementById("tm-keep") || {}).dataset;
  if (!words || window.TravelKeep) return;
  var me = Number(words.person), box = document.getElementById("tr-kept"), out = document.getElementById("tr-sign-out");
  var STORE = "waiting", DRAFT = "draft", QUIET = 45000, busy = false;

  // ---------------------------------------------------------------- the phone's own storage

  function open() {
    return new Promise(function (done, failed) {
      var asked = window.indexedDB.open("shelter-travel", 1);      // throws where a phone has none: the promise then fails
      asked.onupgradeneeded = function () { asked.result.createObjectStore(STORE, {keyPath: "id"}); };
      asked.onsuccess = function () { done(asked.result); };
      asked.onerror = asked.onblocked = function () { failed(asked.error); };
    });
  }

  function store(mode, work) {
    return open().then(function (base) {
      return new Promise(function (done, failed) {
        var all = base.transaction(STORE, mode), asked = work(all.objectStore(STORE));
        all.oncomplete = function () { base.close(); done(asked.result); };
        all.onerror = all.onabort = function () { base.close(); failed(all.error); };
      });
    });
  }

  function save(record) { record.person = me; return store("readwrite", function (rows) { return rows.put(record); }); }
  function remove(id) { return store("readwrite", function (rows) { return rows.delete(id); }); }
  function get(id) {
    return store("readonly", function (rows) { return rows.get(id); }).then(function (one) { return one && one.person === me ? one : null; });
  }

  /* What this person wrote, the oldest first. Not the photos of a form that is still being filled (expense.js, DRAFT). */
  function mine() {
    return store("readonly", function (rows) { return rows.getAll(); }).then(function (rows) {
      return rows.filter(function (one) { return one.person === me && one.id !== DRAFT; }).sort(function (one, other) { return one.at - other.at; });
    }).catch(function () { return []; });
  }

  // ---------------------------------------------------------------- sending

  function post(record, token, progress) {
    return new Promise(function (done, failed) {
      var data = new FormData(), request = new XMLHttpRequest(), timer = null;
      record.fields.forEach(function (pair) { data.append(pair[0], pair[1]); });
      record.files.forEach(function (one) { data.append("photos", one.blob, one.name); });

      function alive() { clearTimeout(timer); timer = setTimeout(function () { request.abort(); }, QUIET); }

      request.open("POST", record.address);
      request.setRequestHeader("X-Requested-With", "XMLHttpRequest");
      request.setRequestHeader("X-CSRFToken", token);
      request.upload.onprogress = function (event) {
        alive();
        if (progress && event.lengthComputable) progress(Math.round(event.loaded / event.total * 100));
      };
      request.onload = function () {
        var body = null;
        clearTimeout(timer);
        try { body = JSON.parse(request.responseText); } catch (error) { /* a page and no answer: a login page, or an error of the server */ }
        done({status: request.status, body: body});
      };
      request.onerror = request.onabort = function () { clearTimeout(timer); failed(new Error("network")); };
      alive();
      request.send(data);
    });
  }

  /* {person, token} of whoever is signed in now, or null. */
  function signedIn() {
    return fetch(words.token, {credentials: "same-origin", cache: "no-store"}).then(function (answer) {
      if (answer.status === 401 || answer.status === 403) return null;
      if (!answer.ok) throw new Error("network");
      return answer.json();
    });
  }

  function deliver(record, token, progress) {
    return post(record, token, progress).then(function (answer) {
      if (answer.status !== 403 || answer.body) return answer;
      return signedIn().then(function (now) {        // the token of the page is too old
        return now && now.person === record.person ? post(record, now.token, progress) : {status: 401};
      });
    }).then(function (answer) {
      var body = answer.body;
      if (answer.status === 200 && body && body.ok === true && body.key) return {state: "ok", body: body};
      if (answer.status === 401) return {state: "out"};
      return body && body.text && answer.status >= 400 && answer.status < 500 ? {state: "refused", body: body} : {state: "away"};
    }).catch(function () { return {state: "away"}; });
  }

  /* Sends one that waited. Resolves to true where the next one may be tried. */
  function again(record, token) {
    return deliver(record, token).then(function (answer) {
      if (answer.state === "ok") return remove(record.id).then(function () { return "sent"; });
      if (answer.state !== "refused") return answer.state;
      record.why = answer.body.text;
      record.other = answer.body.other || "";
      record.twin = answer.body.error === "twin";
      return save(record).then(function () { return "refused"; });
    });
  }

  /* One after the other. only: the id of one that somebody pressed Send for; those that were refused are not tried by themselves. */
  function sendAll(only) {
    if (busy) return Promise.resolve();
    busy = true;
    var sent = 0, stopped = "";
    return mine().then(function (rows) {
      rows = rows.filter(function (one) { return only ? one.id === only : !one.why; });
      if (!rows.length) return null;
      say(words.sending);
      return signedIn().then(function (now) {
        if (!now || now.person !== me) { stopped = "out"; return null; }
        return rows.reduce(function (before, one) {
          return before.then(function () {
            return stopped ? null : again(one, now.token).then(function (state) {
              if (state === "sent") sent += 1;
              else if (state !== "refused") stopped = state;
            });
          });
        }, Promise.resolve());
      });
    }).catch(function () { stopped = "away"; }).then(function () {
      busy = false;
      if (sent && box && !stopped) { say(words.sent); location.reload(); return null; }
      return draw().then(function () { if (stopped) say(stopped === "out" ? words.signedOut : words.failed); });
    });
  }

  // ---------------------------------------------------------------- what is shown

  function make(tag, name, text) {
    var node = document.createElement(tag);
    if (name) node.className = name;
    if (text) node.textContent = text;
    return node;
  }

  function button(text, name, work) {
    var node = make("button", "btn small " + name, text);
    node.type = "button";
    node.addEventListener("click", function () { work(node); });
    return node;
  }

  function say(text) {
    var line = box && box.querySelector("[role=status]");
    if (line) line.textContent = text;
  }

  function card(one) {
    var row = make("div", "exp"), buttons = make("div", "row"), sure = false;
    row.appendChild(make("p", "", one.label));
    row.appendChild(make("p", "s", one.title));
    if (one.why) row.appendChild(make("p", "say warn", one.why + (one.other ? " " + one.other : "")));
    buttons.appendChild(button(one.twin ? words.twin : words.send, "", function () {
      if (one.twin) one.fields.push(["sure", "1"]);
      one.why = "";
      save(one).then(function () { sendAll(one.id); });
    }));
    if (one.why && !one.twin) {
      var link = make("a", "btn small two", words.correct);
      link.href = one.address + "?kept=" + encodeURIComponent(one.id);
      buttons.appendChild(link);
    }
    buttons.appendChild(button(words.delete, "no", function (node) {
      if (sure) { remove(one.id).then(draw); return; }
      sure = true;
      node.textContent = words.sure;
    }));
    row.appendChild(buttons);
    return row;
  }

  function draw() {
    if (!box) return Promise.resolve();
    return mine().then(function (rows) {
      rows = rows.filter(function (one) { return !box.dataset.trip || one.trip === box.dataset.trip; });
      box.textContent = "";
      box.hidden = !rows.length;
      if (!rows.length) return;
      box.appendChild(make("h2", "", words.kept));
      var line = make("p", "s");
      line.setAttribute("role", "status");
      box.appendChild(line);
      rows.forEach(function (one) { box.appendChild(card(one)); });
    });
  }

  // ---------------------------------------------------------------- signing out

  /* Asks what becomes of the expenses that are still here. */
  function leave(rows) {
    var ask = make("section", "card"), title = make("h2", "", words.out.replace("{n}", rows.length));
    title.tabIndex = -1;
    ask.setAttribute("role", "alertdialog");
    ask.appendChild(title);
    ask.appendChild(button(words.outStay, "", function () { location.assign(out.href); }));
    ask.appendChild(make("p", "s", words.outHint));
    ask.appendChild(button(words.outDelete, "no", function (node) {
      if (node.textContent !== words.sure) { node.textContent = words.sure; return; }
      Promise.all(rows.map(function (one) { return remove(one.id); })).then(function () { location.assign(out.href); });
    }));
    ask.appendChild(make("p"));
    ask.appendChild(button(words.outBack, "two", function () { ask.parentNode.removeChild(ask); }));
    document.getElementById("main").insertBefore(ask, document.getElementById("main").firstChild);
    window.scrollTo(0, 0);
    title.focus({preventScroll: true});
  }

  if (out) out.addEventListener("click", function (event) {
    event.preventDefault();
    mine().then(function (rows) { if (rows.length) leave(rows); else location.assign(out.href); });
  });

  window.TravelKeep = {DRAFT: DRAFT, save: save, remove: remove, get: get, mine: mine, deliver: deliver, sendAll: sendAll, me: me};
  // What a form kept of itself (steps.js) is of no use any more once another page has opened.
  if (!document.querySelector("form[data-steps]")) try {
    Object.keys(sessionStorage).forEach(function (name) { if (name.indexOf("travel-form:") === 0) sessionStorage.removeItem(name); });
  } catch (error) { /* a browser that keeps nothing */ }

  // A second press while the answer to the first is still on its way sends nothing, so nobody reads "Somebody changed this" about
  // their own press. Forms that office.js sends look after themselves.
  document.addEventListener("submit", function (event) {
    var form = event.target;
    if (event.defaultPrevented || form.method !== "post" || form.hasAttribute("data-quick")) return;
    if (Date.now() - (+form.dataset.sent || 0) < 10000) { event.preventDefault(); return; }
    form.dataset.sent = Date.now();
    form.classList.add("busy");
  });
  window.addEventListener("pageshow", function () {
    Array.prototype.forEach.call(document.querySelectorAll("form.busy"), function (form) { form.classList.remove("busy"); delete form.dataset.sent; });
  });

  window.addEventListener("online", function () { sendAll(); });
  draw().then(function () { if (navigator.onLine !== false) sendAll(); });
})();
