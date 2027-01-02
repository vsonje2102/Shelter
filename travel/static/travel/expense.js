/* The form of an expense (templates/travel/team/expense.html), together with steps.js and keep.js: the fixed rate, photos made
   smaller before they are sent, sending in the background, and keeping the expense on the phone where that fails. */
(function () {
  "use strict";

  var steps = window.TravelSteps, keep = window.TravelKeep;
  if (!steps || !keep || steps.form.id !== "tm-expense") return;
  var form = steps.form, field = form.elements, list = steps.list, plain = steps.plain, words = steps.words;
  var data = JSON.parse(document.getElementById("tm-data").textContent);
  var photos = [], making = 0, sending = false, keptId = "", changing = !!field.version.value, initial;
  var sayer = document.getElementById("tm-sending"), twin = document.getElementById("tm-twin"), save = form.querySelector("[data-last]");

  function byId(id) { return document.getElementById(id); }

  function rupees(amount) { return "₹" + Number(amount).toLocaleString("en-IN", {maximumFractionDigits: 2}); }

  function pick(name, value) { list(form.elements).forEach(function (one) { if (one.name === name) one.checked = one.value === value; }); }

  function newId() {
    var signs = new Uint8Array(12);
    if (window.crypto && crypto.getRandomValues) crypto.getRandomValues(signs);
    else signs = signs.map(function () { return Math.random() * 256; });
    return Date.now().toString(36) + "-" + list(signs).map(function (one) { return ("0" + one.toString(16)).slice(-2); }).join("");
  }

  // ---------------------------------------------------------------- the fixed rate

  function people() { return document.querySelector("[data-step=people]") ? steps.values("people").length : 1; }

  /* {one: for one person, all: the whole amount}, or null. */
  function rate() {
    var head = steps.value("head"), fare = data.rates.fare, mode = steps.value("mode"), one = "";
    if (head === "local") return data.rates.local ? {one: data.rates.local, all: data.rates.local} : null;
    if (head === "fare") one = mode in fare ? fare[mode] : fare[""] || "";
    return one ? {one: one, all: one * people()} : null;
  }

  steps.changed.push(function () {
    var box = byId("tm-fixed"), now = rate();
    if (!box) return;
    box.hidden = !now;
    if (!now) { pick("fixed", ""); form.querySelector("[data-if='fixed=no|']").hidden = false; return; }
    byId("tm-fixed-text").textContent = steps.fill(words.fixed, {amount: rupees(now.all)});
    byId("tm-fixed-more").textContent = people() > 1 && steps.value("head") === "fare" ? rupees(now.one) + " × " + people() : "";
  });
  form.addEventListener("change", function (event) {
    if (event.target.name === "head") { pick("what", ""); pick("fixed", ""); pick("paper", ""); steps.refresh(); }
  }, true);
  steps.checks.amount = function () {
    if (steps.value("fixed") === "yes") return "";
    var typed = plain(field.amount.value);
    return /^\d{1,9}(\.\d{1,2})?$/.test(typed) && Number(typed) > 0 ? "" : form.querySelector("[data-step=amount]").dataset.miss;
  };
  steps.answers.amount = function () {
    if (steps.value("fixed") === "yes" && rate()) return rupees(rate().all);
    return field.amount.value ? rupees(plain(field.amount.value)) : "";
  };
  steps.open.paper = function () { return !steps.value("paper"); };
  steps.shown.push(function (name) { if (name === "paper" && !steps.value("paper")) pick("paper", data.papers[steps.value("head")]); });

  // One tap on "You paid these before" fills what it was and the amount.
  form.addEventListener("click", function (event) {
    var link = event.target.closest("[data-before]");
    if (!link) return;
    event.preventDefault();
    var given = new URLSearchParams(link.getAttribute("href").slice(1));
    ["head", "what", "mode", "pay"].forEach(function (name) { pick(name, given.get(name) || ""); });
    field.what_text.value = given.get("what_text") || "";
    pick("fixed", "no");
    field.amount.value = given.get("amount");
    steps.refresh();
    steps.hurry();
  });

  // ---------------------------------------------------------------- photos

  // A picture that lies on its side and says so. A phone that does not turn it would also send bills lying on their side.
  var LYING = "/9j/4AAQSkZJRgABAQAAAQABAAD/4QAiRXhpZgAATU0AKgAAAAgAAQESAAMAAAABAAYAAAAAAAD/2wBDAFA3PEY8MlBGQUZaVVBfeMiCeG5uePWvuZHI//////////////" +
    "//////////////////////////////////////wAALCAAIABABAREA/8QAFQABAQAAAAAAAAAAAAAAAAAAAAP/xAAUEAEAAAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/ALj/2Q==";
  var LONG = 2000, VERY_LONG = 5000, SMALL_ENOUGH = 500 * 1024, WAIT = 20000, turns = {};

  function bitmap(file) { return window.createImageBitmap(file); }

  function element(file) {
    return new Promise(function (done, failed) {
      var picture = new Image(), address = URL.createObjectURL(file);
      picture.onload = function () { URL.revokeObjectURL(address); done(picture); };
      picture.onerror = function () { URL.revokeObjectURL(address); failed(new Error("picture")); };
      picture.src = address;
    });
  }

  function lying() {
    var text = atob(LYING), bytes = new Uint8Array(text.length);
    for (var place = 0; place < text.length; place += 1) bytes[place] = text.charCodeAt(place);
    return new Blob([bytes], {type: "image/jpeg"});
  }

  /* The picture, read by this way where it turns photos upright. */
  function read(way, name, file) {
    if (!turns[name]) turns[name] = Promise.resolve().then(function () { return way(lying()); }).then(function (one) {
      if ((one.naturalWidth || one.width) >= (one.naturalHeight || one.height)) throw new Error("not turned");
    });
    return turns[name].then(function () { return way(file); });
  }

  function smaller(file) {
    return read(bitmap, "bitmap", file).catch(function () { return read(element, "element", file); }).then(function (picture) {
      var wide = picture.naturalWidth || picture.width, high = picture.naturalHeight || picture.height, longest = Math.max(wide, high);
      var part = Math.min(1, (longest > Math.min(wide, high) * 2.6 ? VERY_LONG : LONG) / longest);
      if (part === 1 && file.type === "image/jpeg" && file.size < SMALL_ENOUGH) return file;
      var canvas = document.createElement("canvas"), pen = canvas.getContext("2d");
      canvas.width = Math.max(1, Math.round(wide * part));
      canvas.height = Math.max(1, Math.round(high * part));
      pen.fillStyle = "#fff";
      pen.fillRect(0, 0, canvas.width, canvas.height);
      pen.imageSmoothingQuality = "high";
      pen.drawImage(picture, 0, 0, canvas.width, canvas.height);
      if (picture.close) picture.close();
      return new Promise(function (done) {
        canvas.toBlob(function (blob) {
          canvas.width = canvas.height = 0;       // gives the memory back at once
          done(blob && blob.size && (blob.size < file.size || file.type !== "image/jpeg") ? blob : file);
        }, "image/jpeg", .8);
      });
    });
  }

  function isPdf(file) { return file.type === "application/pdf" || /\.pdf$/i.test(file.name || ""); }

  /* Whatever goes wrong, the photo itself is sent as it is. */
  function ready(file) {
    if (isPdf(file)) return Promise.resolve(file);
    return Promise.race([smaller(file), new Promise(function (done) { setTimeout(done, WAIT, file); })]).catch(function () { return file; });
  }

  function add(files) {
    making += files.length;
    drawPhotos();
    return files.reduce(function (before, file) {
      return before.then(function () { return ready(file); }).then(function (blob) {
        making -= 1;
        photos.push({name: blob === file ? file.name || "bill.jpg" : "bill.jpg", blob: blob, pdf: isPdf(file)});
        drawPhotos();
      });
    }, Promise.resolve());
  }

  function old() { return steps.values("keep").length; }

  function drawPhotos() {
    var box = byId("tm-new");
    list(box.querySelectorAll("img")).forEach(function (one) { URL.revokeObjectURL(one.src); });
    box.textContent = "";
    photos.forEach(function (one) {
      var card = document.createElement("div"), button = document.createElement("button"), shown = document.createElement(one.pdf ? "p" : "img");
      if (one.pdf) shown.textContent = one.name || words.pdf; else { shown.alt = words.photos_q; shown.src = URL.createObjectURL(one.blob); }
      button.type = "button";
      button.className = "plain";
      button.textContent = words.remove;
      button.addEventListener("click", function () { photos.splice(photos.indexOf(one), 1); drawPhotos(); });
      card.appendChild(shown);
      card.appendChild(button);
      box.appendChild(card);
    });
    byId("tm-busy").hidden = !making;
    save.disabled = making > 0 || sending;
    later();
  }

  function asksPhoto() {
    var bill = steps.value("has_bill"), proof = steps.value("proof"), give = steps.value("give");
    return bill === "no" && proof === "shot" || (bill === "yes" || proof === "voucher") && (give === "photo" || give === "both");
  }

  function later() { byId("tm-later").hidden = !asksPhoto() || photos.length + old() + making > 0; }

  list(form.querySelectorAll("input[type=file]")).forEach(function (one) {
    one.removeAttribute("name");                  // the photos in the list are sent, not what the button last had
    one.addEventListener("change", function () {
      var files = list(one.files);
      one.value = "";
      add(files);
    });
  });
  list(form.querySelectorAll("[data-drop]")).forEach(function (button) {
    button.addEventListener("click", function () {
      var card = button.closest("[data-old]");
      card.querySelector("input").checked = false;
      card.hidden = true;
      later();
    });
  });
  steps.changed.push(later);
  steps.open.photos = function () { return !(photos.length + old()); };
  steps.answers.photos = function () { return photos.length + old() ? String(photos.length + old()) : ""; };

  // ---------------------------------------------------------------- sending

  function label() {
    var what = form.querySelector("[name=what]:checked");
    return [what.value === "own" ? field.what_text.value : what.closest("label").textContent.trim(), steps.answers.amount(),
            steps.day(steps.value("day") === "before" ? field.day_before.value : steps.value("day"))].filter(Boolean).join(" · ");
  }

  function pack(sure) {
    var fields = steps.pairs().filter(function (pair) { return pair[0] !== "sure"; });
    if (sure) fields.push(["sure", "1"]);
    return {
      id: changing ? "change " + location.pathname : field.sent_id.value, person: keep.me, trip: data.trip, address: location.pathname, at: Date.now(),
      title: data.title, label: label(), why: "", fields: fields,
      files: (asksPhoto() ? photos : []).map(function (one) { return {name: one.name, blob: one.blob}; })
    };
  }

  function say(text, bad) { sayer.textContent = text; sayer.hidden = !text; sayer.classList.toggle("bad", !!bad); }

  function lock(on) { sending = on; drawPhotos(); }

  function send(sure) {
    if (sending || making) return;
    var record = pack(sure === true);
    twin.hidden = true;
    lock(true);
    say(words.sending);
    keep.deliver(record, field.csrfmiddlewaretoken.value, function (part) { say(steps.fill(words.sending_n, {n: part})); }).then(function (answer) {
      if (answer.state === "ok") return gone(answer.body.next);
      lock(false);
      say("");
      if (answer.state === "refused") return refused(answer.body);
      return keep.save(record).then(function () { stays(answer.state === "out" ? words.kept_out : words.kept_ok); },
                                    function () { say(words.not_sent, true); });
    });
  }

  function gone(address) {
    return (keptId ? keep.remove(keptId).catch(function () {}) : Promise.resolve()).then(function () {
      if (!changing) field.sent_id.value = newId();      // a page that the back key brings back is a new expense
      location.replace(address);
    });
  }

  function refused(body) {
    if (body.error !== "twin") { steps.fail(body.step || "look", body.text); return; }
    byId("tm-twin-text").textContent = body.text;
    byId("tm-twin-other").textContent = body.other || "";
    twin.hidden = false;
    twin.scrollIntoView({block: "center"});
  }

  form.querySelector("[data-sure]").addEventListener("click", function (event) { event.preventDefault(); send(true); });
  steps.send = send;

  /* It is on the phone now. The page stays, because without a network no other page opens: the next expense can be written. */
  function stays(text) {
    var box = byId("tm-stays");
    box.querySelector("p").textContent = text;
    box.hidden = false;
    form.hidden = true;
    document.querySelector(".bar").hidden = true;
    window.scrollTo(0, 0);
  }

  if (!changing) byId("tm-next-one").addEventListener("click", function () {
    byId("tm-stays").hidden = true;
    form.hidden = false;
    document.querySelector(".bar").hidden = false;
    photos = [];
    keptId = "";
    steps.restore(initial);
    field.sent_id.value = newId();
    drawPhotos();
    steps.again();
  });

  // ---------------------------------------------------------------- start

  function start() { initial = steps.pairs(); steps.start(); drawPhotos(); }

  function fromPhone(one) {
    if (!one) { start(); return; }
    keptId = one.id;
    initial = steps.pairs();
    photos = one.files.map(function (file) { return {name: file.name, blob: file.blob, pdf: isPdf({type: file.blob.type, name: file.name})}; });
    form.dataset.start = "look";
    steps.restore(one.fields);
    list(form.querySelectorAll("[data-old]")).forEach(function (card) { card.hidden = !card.querySelector("input").checked; });
    steps.start();
    drawPhotos();
  }

  if (!changing) field.sent_id.value = newId();
  var wantedId = new URLSearchParams(location.search).get("kept");
  if (wantedId) keep.get(wantedId).then(fromPhone, start); else start();
})();
