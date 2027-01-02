/* A tap on plus, minus or a size of paper saves it and shows the new pages in the same place. Without this file each tap opens the
   page again at the same bill. */
(function () {
  "use strict";
  var pages = document.getElementById("bl-pages"), say = document.getElementById("bl-say"), busy = false;
  if (!pages || !say || !window.fetch || !window.FormData) return;

  function tell(text, bad) { say.textContent = text; say.className = bad ? "say bad" : "say"; say.hidden = !text; }

  /* The new pages in place of the old ones. Photos that are there already are not loaded again. */
  function show(html, place, name, value) {
    var before = place.getBoundingClientRect().top, old = {};
    Array.prototype.forEach.call(pages.querySelectorAll("img"), function (img) { (old[img.getAttribute("src")] = old[img.getAttribute("src")] || []).push(img); });
    var fresh = document.createElement("div");
    fresh.innerHTML = html;
    Array.prototype.forEach.call(fresh.querySelectorAll("img"), function (img) {
      var same = (old[img.getAttribute("src")] || []).shift();
      if (same && same.complete && same.naturalWidth) { same.setAttribute("style", img.getAttribute("style")); img.parentNode.replaceChild(same, img); }
    });
    while (pages.firstChild) pages.removeChild(pages.firstChild);
    while (fresh.firstChild) pages.appendChild(fresh.firstChild);
    var again = document.getElementById(place.id);
    if (!again) return;
    window.scrollBy(0, again.getBoundingClientRect().top - before);
    var button = name === "paper" ? again.querySelector("button[value='" + value + "']") : again.querySelectorAll("button")[name];
    if (button && button.disabled) button = again.querySelector("button:not([disabled])");
    if (button) { try { button.focus({ preventScroll: true }); } catch (error) { button.focus(); } }
  }

  pages.addEventListener("click", function (event) {
    var button = event.target.closest("button"), form = button && button.form;
    if (!form || !button.name) return;
    event.preventDefault();
    if (busy) return;
    busy = true;
    pages.setAttribute("aria-busy", "true");
    tell(say.getAttribute("data-saving"));
    var place = form.closest(".bl-one"), data = new FormData(form);
    var name = button.name === "paper" ? "paper" : Array.prototype.indexOf.call(form.querySelectorAll("button"), button);
    data.append(button.name, button.value);
    fetch(form.action, { method: "POST", body: data, credentials: "same-origin", headers: { "X-Requested-With": "XMLHttpRequest" } }).then(function (answer) {
      if (answer.redirected) { window.location.reload(); return; }     /* signed out meanwhile */
      var json = (answer.headers.get("Content-Type") || "").indexOf("json") > 0;
      return (json ? answer.json() : answer.text()).then(function (body) {
        if (answer.ok && !json) { show(body, place, name, button.value); tell(""); } else tell(json && body.text || say.getAttribute("data-failed"), true);
      });
    }).catch(function () { tell(say.getAttribute("data-failed"), true); }).then(function () { busy = false; pages.removeAttribute("aria-busy"); });
  });
}());
