/* The form that asks for an advance (templates/travel/team/ask.html), together with steps.js: the day of return in words, and the
   count of the advance, which the server works out (ask/count.json). Also the two small forms for other days (days.html) and for
   one more person (people.html), and the search in the staff list. */
(function () {
  "use strict";

  function dateText(date) { return date.getFullYear() + "-" + ("0" + (date.getMonth() + 1)).slice(-2) + "-" + ("0" + date.getDate()).slice(-2); }

  /* 2027-01-31, 1 -> 2027-02-01 */
  function moved(text, days) {
    var date = new Date(text + "T12:00:00");
    date.setDate(date.getDate() + days);
    return dateText(date);
  }

  // ---------------------------------------------------------------- the staff list

  Array.prototype.forEach.call(document.querySelectorAll("[data-search]"), function (field) {
    var rows = Array.prototype.slice.call(field.parentNode.querySelectorAll("[data-find]"));
    field.addEventListener("input", function () {
      var wanted = field.value.trim().toLowerCase();
      rows.forEach(function (one) { one.hidden = one.dataset.find.indexOf(wanted) < 0 && !one.querySelector("input").checked; });
    });
  });

  // ---------------------------------------------------------------- other days for a trip

  (function () {
    var form = document.getElementById("tm-days");
    if (!form) return;
    var words = JSON.parse(document.getElementById("tm-words").textContent), says = document.getElementById("tm-says"), rule = says.textContent;
    var longer = document.getElementById("tm-longer"), own = document.getElementById("tm-own"), start = form.elements.start, end = form.elements.end;

    function apart(from, to) { return Math.round((new Date(to + "T12:00:00") - new Date(from + "T12:00:00")) / 864e5); }

    function count(number) { return number === 1 ? words.day_1 : words.days_n.replace("{n}", number); }

    function show() {
      var more = 0, fewer = 0, other = form.querySelector("[name=reason]:checked");
      if (start.value && end.value) {
        more = Math.max(apart(start.value, form.dataset.start), 0) + Math.max(apart(form.dataset.end, end.value), 0);
        fewer = Math.max(apart(form.dataset.start, start.value), 0) + Math.max(apart(end.value, form.dataset.end), 0);
      }
      longer.hidden = !more;
      own.hidden = !other || other.value !== "other";
      says.textContent = [more && words.longer.replace("{days}", count(more)),
                          fewer && words.shorter.replace("{days}", count(fewer))].filter(Boolean).join(" ") || rule;
      says.classList.toggle("warn", more > 0);
      form.querySelector("button.btn:not([type])").disabled = !(more || fewer) || more > 0 && !other;
    }

    form.addEventListener("click", function (event) {
      var button = event.target.closest("[data-move]");
      if (!button || !end.value) return;
      var day = moved(end.value, +button.dataset.move);
      if (day >= end.min && day <= end.max) end.value = day;
      show();
    });
    form.addEventListener("change", show);
    show();
  })();

  // ---------------------------------------------------------------- asking for an advance

  var steps = window.TravelSteps;
  if (!steps || steps.form.id !== "tm-ask") return;
  var form = steps.form, list = steps.list, plain = steps.plain, field = form.elements;
  var amount = field.amount, until = document.getElementById("tm-until");
  var why = document.getElementById("tm-why"), missing = document.getElementById("tm-missing");
  var total = amount.dataset.total || null, lacks = !missing.hidden, asked = "", turn = 0, timer = null;
  var wanted = form.dataset.open === "money";       // the server counted and misses something here: then the reason is asked in any case

  // ---------------------------------------------------------------- days

  function days() {
    var start = field.start.value, count = +plain(field.days.value);
    if (!start || !(count >= 1)) return "";
    return moved(start, count - 1);
  }

  steps.changed.push(function () {
    var end = days();
    until.hidden = !end;
    until.textContent = end ? steps.fill(steps.words.until, {day: steps.day(end)}) : "";
    list(form.querySelectorAll("[data-day]")).forEach(function (one) { one.setAttribute("aria-pressed", one.dataset.day === field.start.value); });
  });
  steps.checks.when = function () {
    var count = +plain(field.days.value);
    if (!field.start.value) return "";        // the usual check says so
    return count >= +field.days.dataset.min && count <= +field.days.dataset.max ? "" : form.querySelector("[data-step=when]").dataset.count;
  };
  steps.answers.when = function () {
    var end = days();
    return steps.day(field.start.value) + (end && end !== field.start.value ? " – " + steps.day(end) : "");
  };
  form.addEventListener("click", function (event) {
    var button = event.target.closest("[data-day]");
    if (!button) return;
    field.start.value = button.dataset.day;
    steps.refresh();
  });

  // ---------------------------------------------------------------- city and people

  field.origin.addEventListener("change", from);
  field.origin_new.addEventListener("input", from);

  function from() {
    var other = field.origin.value === "new";
    document.getElementById("tm-from").textContent = other ? field.origin_new.value : field.origin.options[field.origin.selectedIndex].textContent;
  }

  steps.answers.who = function () {
    var names = list(form.querySelectorAll("input[name=people]:checked")).map(function (one) {
      return one.closest("label").querySelector("[data-name]") || one.closest("label").querySelector("span");
    });
    return [form.querySelector("[data-step=who] .on [data-name]")].concat(names).map(function (one) { return one.textContent.trim(); }).join(", ");
  };

  // ---------------------------------------------------------------- the amount

  var COUNTED = ["place", "place_new", "origin", "origin_new", "start", "days", "people", "trip"];

  function query() {
    return steps.pairs().filter(function (pair) { return COUNTED.indexOf(pair[0]) >= 0; }).map(function (pair) {
      return pair.map(encodeURIComponent).join("=");
    }).join("&");
  }

  function line(one) {
    var row = document.createElement("p"), name = document.createElement("span"), sum = document.createElement("b");
    row.className = "line";
    name.textContent = one.name;
    sum.textContent = one.amount;
    if (one.more) {
      var more = document.createElement("span");
      more.className = "s";
      more.textContent = one.more;
      name.appendChild(document.createElement("br"));
      name.appendChild(more);
    }
    row.appendChild(name);
    row.appendChild(sum);
    return row;
  }

  function draw(found) {
    var box = document.getElementById("tm-count");
    box.textContent = "";
    lacks = !found.lines || found.missing;
    missing.hidden = !lacks;
    (found.lines || []).forEach(function (one) { box.appendChild(line(one)); });
    list(form.querySelectorAll("[data-taken]")).forEach(function (one) {
      one.textContent = "";
      (found.taken || []).forEach(function (text) {
        var say = document.createElement("p");
        say.className = "say warn";
        say.textContent = text;
        one.appendChild(say);
      });
    });
    if (!found.lines) return;
    var sum = line({name: box.dataset.total, amount: found.total_text});
    sum.className = "line sum";
    box.appendChild(sum);
    // An amount that was typed stays; one that was only counted follows the new count.
    if (!amount.value || plain(amount.value) === total) amount.value = found.total === "0" && lacks ? "" : found.total;
    total = found.total;
    steps.refresh();
  }

  function count() {
    var now = query(), mine;
    if (now === asked) return;
    asked = now;
    mine = ++turn;
    Promise.resolve().then(function () { return fetch(form.dataset.count + "?" + now, {credentials: "same-origin", cache: "no-store"}); }).then(function (answer) {
      if (!answer.ok) throw new Error(answer.status);
      return answer.json();
    }).then(function (found) { if (mine === turn) draw(found); }).catch(function () {
      if (mine !== turn) return;
      asked = "";           // asked again at the next question
      draw({lines: null});
      document.getElementById("tm-count").textContent = steps.words.not_counted;
    });
  }

  steps.shown.push(function (name) { if (name === "who" || name === "money") count(); });
  steps.changed.push(function () {
    clearTimeout(timer);
    if (!form.querySelector("[data-step=who]").hidden) timer = setTimeout(count, 300);
    var typed = plain(amount.value);
    why.hidden = lacks && !wanted || field.no_advance.checked || !typed || Number(typed) === Number(total);
    // "Need less" says nothing about more money, and the other way round. Nothing is left out where the total is not known.
    var known = total !== null && !lacks, less = Number(typed) < Number(total);
    list(why.querySelectorAll("input[type=radio]")).forEach(function (one) {
      var label = one.closest("label");
      label.hidden = known && one.value !== "other" && (one.value === "need_less") !== less;
      if (label.hidden) one.checked = false;
    });
    if (why.hidden) list(why.querySelectorAll("input:checked")).forEach(function (one) { one.checked = false; });
    document.getElementById("tm-keeps").hidden = field.no_advance.checked || !form.querySelector("input[name=people]:checked");
  });
  steps.near.money = why;
  steps.checks.money = function () {
    if (why.hidden || steps.value("reason")) return "";
    return why.dataset.miss;
  };

  steps.start();
})();
