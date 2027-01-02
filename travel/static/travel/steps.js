/* Turns a long form into one question at a time. Without this script the same form stands on the page with all its questions.

   <form data-steps data-start="when" data-open="money">   data-open: the question with the problem, after an error
   <section data-step="when" data-if="head=fare|local has_bill=yes or day=before" data-short="Days" data-miss="Pick the day.">
     data-if    asked only while these fields have these values; also on parts inside a question
     data-auto  a tapped answer goes on to the next question (not for an answer with data-stay)
     data-some  at least one box has to be ticked
   [data-required] is required only while its part is asked for. [data-summary] gets all answers, each with a button to change it:
   after such a change, or where the form starts at a later question, Next goes to the next question that is not answered yet, or
   back to the last one. */
(function () {
  "use strict";

  document.body.classList.add("by-step");        // shows what works only with a script, on every page that has this file
  var form = document.querySelector("form[data-steps]");
  if (!form) return;
  var words = JSON.parse(document.getElementById("tm-words").textContent);
  var sections = list(form.querySelectorAll("[data-step]"));
  var bar = document.querySelector(".bar i"), back = form.querySelector("[data-back]");
  var onward = form.querySelector("[data-next]"), last = form.querySelector("[data-last]");
  var HELD = "travel-form:" + location.pathname;
  // What the two forms hook into: rules of their own (checks, open, answers), what happens when a question is shown or something changed.
  var api = window.TravelSteps = {
    form: form, words: words, checks: {}, open: {}, answers: {}, near: {}, shown: [], changed: [], send: null, waits: false,
    go: go, hurry: hurry, fail: fail, refresh: refresh, value: value, values: values, pairs: pairs, restore: restore, forget: forget,
    day: dayWords, plain: plain, fill: fill, list: list
  };
  var here = null, entry = "", fast = false, tapped = 0;

  // ---------------------------------------------------------------- small helpers

  function list(nodes) { return Array.prototype.slice.call(nodes); }

  /* What was typed, with plain digits: १,२०० -> 1200, ₹500/- -> 500 */
  function plain(text) {
    return String(text).replace(/[०-९]/g, function (sign) { return sign.charCodeAt(0) - 0x966; }).replace(/[,\s₹]|\/-$/g, "");
  }

  function fill(text, more) { return text.replace(/\{(\w+)\}/g, function (all, name) { return name in more ? more[name] : all; }); }

  /* 2027-01-05 -> Tuesday, 5 Jan */
  function dayWords(text) {
    var part = /^(\d{4})-(\d\d)-(\d\d)$/.exec(text || "");
    if (!part) return "";
    var date = new Date(+part[1], part[2] - 1, +part[3]);
    return words.weekdays[(date.getDay() + 6) % 7] + ", " + date.getDate() + " " + words.months[date.getMonth()];
  }

  /* Tue; मंगळ */
  function shortDay(text) {
    var name = dayWords(text).split(",")[0];
    return /वार$/.test(name) ? name.replace(/वार$/, "") : name.slice(0, 3);
  }

  function isBox(one) { return one.type === "radio" || one.type === "checkbox"; }

  function controls(name) { return list(form.elements).filter(function (one) { return one.name === name; }); }

  function values(name) {
    return controls(name).filter(function (one) { return !isBox(one) || one.checked; }).map(function (one) { return one.value; });
  }

  function value(name) { return values(name)[0] || ""; }

  function fits(rule) {
    return rule.split(" or ").some(function (part) {
      return part.split(" ").every(function (one) {
        var pair = one.split("=");
        return pair[1].split("|").indexOf(value(pair[0])) >= 0;
      });
    });
  }

  function asked() { return sections.filter(function (one) { return !one.dataset.if || fits(one.dataset.if); }); }

  // ---------------------------------------------------------------- what is shown

  function refresh() {
    list(form.querySelectorAll("[data-if]:not([data-step])")).forEach(function (one) { one.hidden = !fits(one.dataset.if); });
    list(form.querySelectorAll(".pick input")).forEach(function (one) { one.parentNode.classList.toggle("on", one.checked); });
    api.changed.forEach(function (one) { one(); });
    place();
    remember();
  }

  function place() {
    if (!here) return;
    var now = asked(), number = now.indexOf(here);
    if (bar) bar.style.width = Math.round((number + 1) / now.length * 100) + "%";
    onward.hidden = number === now.length - 1;
    last.hidden = !onward.hidden;
  }

  function show(section, quiet) {
    here = section;
    sections.forEach(function (one) { one.hidden = one !== section; });
    api.shown.forEach(function (one) { one(section.dataset.step); });
    refresh();
    list(section.querySelectorAll("[data-summary]")).forEach(summary);
    if (quiet) return;
    window.scrollTo(0, 0);
    var title = section.querySelector("h2");
    title.tabIndex = -1;
    title.focus({preventScroll: true});
  }

  function go(name) {
    var section = asked().filter(function (one) { return one.dataset.step === name; })[0];
    if (!section) return;
    if (section !== here) history.pushState({step: name, back: true}, "");
    show(section);
  }

  // The back key of the phone goes to the question before, and only from the first one out of the form.
  window.addEventListener("popstate", function (event) {
    var name = event.state && event.state.step;
    var section = asked().filter(function (one) { return one.dataset.step === name; })[0];
    if (section) show(section);
  });

  back.addEventListener("click", function (event) {
    var now = asked(), number = now.indexOf(here);
    if (history.state && history.state.back) { event.preventDefault(); history.back(); }
    else if (number > 0 && here.dataset.step !== entry) {
      event.preventDefault();
      history.replaceState({step: now[number - 1].dataset.step}, "");
      show(now[number - 1]);
    }
  });

  // ---------------------------------------------------------------- is the answer there

  function inside(section) {
    return list(form.elements).filter(function (one) {
      if (!section.contains(one) || one.disabled) return false;
      for (var node = one; node !== section; node = node.parentNode) if (node.hidden) return false;
      return true;
    });
  }

  /* What is wrong with this question, or "". */
  function wrong(section) {
    var check = api.checks[section.dataset.step], fields = inside(section);
    var text = check ? check() : "";
    if (text) return text;
    var bad = fields.some(function (one) {
      if (!isBox(one) && one.required && !one.value.trim()) return true;
      return !one.checkValidity();
    });
    if (section.hasAttribute("data-some") && !fields.some(function (one) { return one.checked; })) bad = true;
    return bad ? section.dataset.miss || "?" : "";
  }

  /* Not answered yet, or something the person should look at once more. */
  function open(section) {
    var more = api.open[section.dataset.step];
    return wrong(section) || more && more();
  }

  function say(section, text) {
    var box = section.querySelector("[data-error]"), near = text && api.near[section.dataset.step];
    if (near && !near.hidden) near.parentNode.insertBefore(box, near);      // beside what is missing, where the question is long
    box.textContent = text;
    box.hidden = !text;
    if (text) box.scrollIntoView({block: "center"});
  }

  /* The server found something: opens that question. */
  function fail(name, text) {
    var section = asked().filter(function (one) { return one.dataset.step === name; })[0] || sections[sections.length - 1];
    if (here !== section) go(section.dataset.step);
    say(section, text);
  }

  function next() {
    var text = wrong(here);
    say(here, text);
    if (text) return;
    var now = asked(), number = now.indexOf(here), to = now[number + 1];
    if (fast) to = now.slice(number + 1).filter(open)[0] || now[now.length - 1];
    if (to) go(to.dataset.step);
  }

  /* Most answers are there already: from now on only to questions that are not answered. */
  function hurry() { fast = true; next(); }

  onward.addEventListener("click", next);

  form.addEventListener("submit", function (event) {
    if (here !== asked().slice(-1)[0]) { event.preventDefault(); next(); return; }
    var bad = asked().filter(wrong)[0];
    if (bad) {
      event.preventDefault();
      if (bad !== here) { fast = true; go(bad.dataset.step); }
      say(bad, wrong(bad));
      return;
    }
    if (api.send) { event.preventDefault(); api.send(); return; }
    note("sent");             // the sign-in may be over: then the login page comes now, and after it this form once more
    setTimeout(function () { last.disabled = true; }, 0);
  });
  window.addEventListener("pageshow", function () { last.disabled = false; });

  // ---------------------------------------------------------------- answers

  ["pointerdown", "touchstart", "mousedown"].forEach(function (name) { form.addEventListener(name, function () { tapped = Date.now(); }, true); });

  form.addEventListener("click", function (event) {
    var one = event.target, step = one.closest && one.closest("[data-add]");
    if (step) {
      var field = form.elements[step.dataset.for], least = +field.dataset.min || 0, most = +field.dataset.max || 1e9;
      field.value = Math.min(most, Math.max(least, (parseInt(plain(field.value), 10) || 0) + +step.dataset.add));
      field.dispatchEvent(new Event("input", {bubbles: true}));
      return;
    }
    // Arrow keys pick answers too; only a finger or a mouse goes on by itself.
    if (one.type === "radio" && here.hasAttribute("data-auto") && !one.hasAttribute("data-stay") && Date.now() - tapped < 1500) {
      tapped = 0;
      var from = here;
      setTimeout(function () { if (here === from) next(); }, 120);
    }
  });
  form.addEventListener("change", function () { say(here, ""); refresh(); });
  form.addEventListener("input", function (event) { if (isBox(event.target)) return; api.changed.forEach(function (one) { one(); }); remember(); });

  function answer(section) {
    var own = api.answers[section.dataset.step];
    if (own) return own();
    return inside(section).map(function (one) {
      if (one.closest("[data-no-answer]") || ["hidden", "search", "file"].indexOf(one.type) >= 0) return "";
      // "Another city" says nothing: what was typed below it does.
      if (isBox(one) && (!one.checked || ["own", "new", "before"].indexOf(one.value) >= 0)) return "";
      return isBox(one) ? one.closest("label").querySelector("span").textContent.trim() : one.type === "date" ? dayWords(one.value) : one.value.trim();
    }).filter(Boolean).join(", ");
  }

  function summary(box) {
    box.textContent = "";
    asked().forEach(function (section) {
      if (section === here) return;
      var line = document.createElement("div"), text = document.createElement("span"), button = document.createElement("button");
      var what = document.createElement("span"), said = document.createElement("b");
      line.className = "tm-answer"; what.className = "s"; button.className = "plain"; button.type = "button";
      what.textContent = section.dataset.short;
      said.textContent = answer(section) || "–";
      button.textContent = box.dataset.summary;
      button.setAttribute("aria-label", box.dataset.summary + ": " + section.dataset.short);
      button.addEventListener("click", function () { fast = true; go(section.dataset.step); });
      text.appendChild(what); text.appendChild(said); line.appendChild(text); line.appendChild(button); box.appendChild(line);
    });
  }

  // ---------------------------------------------------------------- keeping and giving back what was typed

  function pairs() {
    return list(form.elements).filter(function (one) {
      return one.name && one.name !== "csrfmiddlewaretoken" && ["file", "submit", "button"].indexOf(one.type) < 0 && (!isBox(one) || one.checked);
    }).map(function (one) { return [one.name, one.value]; });
  }

  function restore(given) {
    list(form.elements).forEach(function (one) {
      var mine = given.filter(function (pair) { return pair[0] === one.name; }).map(function (pair) { return pair[1]; });
      if (isBox(one)) one.checked = mine.indexOf(one.value) >= 0;
      else if (mine.length && one.type !== "file" && one.name !== "csrfmiddlewaretoken") one.value = mine[0];
    });
    refresh();
  }

  function note(more) {
    var now = {at: Date.now(), step: here.dataset.step, pairs: pairs(), person: person(), language: more === "language", sent: more === "sent"};
    try { sessionStorage.setItem(HELD, JSON.stringify(now)); } catch (error) { /* then the form starts empty */ }
  }

  function person() { return (document.getElementById("tm-keep") || {dataset: {}}).dataset.person || ""; }

  // The other language loads the page again; the answers come along.
  list(document.querySelectorAll(".top form")).forEach(function (one) { one.addEventListener("submit", function () { note("language"); }); });

  // A small phone closes the page while its camera is open, and a page that could not be sent is opened again with the back key.
  // So a new form is also kept while it is filled. keep.js forgets it on every other page.
  function remember() { if (here && !value("version")) note(); }

  function forget() { try { sessionStorage.removeItem(HELD); } catch (error) { /* nothing was kept */ } }

  /* The same page once more, and not opened with a link or a button. */
  function cameBack() {
    var all = window.performance && performance.getEntriesByType ? performance.getEntriesByType("navigation") : [];
    return all.length ? all[0].type === "reload" || all[0].type === "back_forward" : !!(window.performance && performance.navigation && performance.navigation.type);
  }

  function held() {
    try {
      var found = JSON.parse(sessionStorage.getItem(HELD) || "null");
      forget();
      if (!found || found.person !== person()) return null;
      if (form.dataset.open && found.sent) return null;      // it was sent, and the server found something: its answers count
      return Date.now() - found.at < (found.language ? 60000 : found.sent || cameBack() ? 12 * 36e5 : 0) ? found : null;
    } catch (error) { return null; }
  }

  // ---------------------------------------------------------------- start

  api.start = function () {
    var kept = held(), now;
    if (kept) restore(kept.pairs);
    if (kept && kept.sent && document.getElementById("tm-still")) document.getElementById("tm-still").hidden = false;
    refresh();
    now = asked();
    var name = kept ? kept.step : form.dataset.open || form.dataset.start;
    if (name) fast = true;
    var first = now.filter(function (one) { return one.dataset.step === name; })[0] || now[0];
    if (!kept && !form.dataset.open) entry = first.dataset.step;   // Back on this one leaves the form
    history.replaceState({step: first.dataset.step}, "");
    show(first, true);
    if (!kept && form.dataset.open) say(first, first.querySelector("[data-error]").textContent);
  };

  /* From the first question once more. */
  api.again = function () { fast = false; go(sections[0].dataset.step); };

  form.noValidate = true;
  form.classList.add("by-step");
  list(form.querySelectorAll("[data-required]")).forEach(function (one) { one.required = true; });
  list(form.querySelectorAll("[data-weekday]")).forEach(function (one) { one.textContent = shortDay(one.dataset.weekday); });
  // ask.js and expense.js start the form once their own rules are in place; this is for the case that they do not load.
  window.addEventListener("load", function () { if (!here && !api.waits) api.start(); });
})();
