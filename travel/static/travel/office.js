/* Pages of managers and accounts. Everything works without this file too: it only saves taps and loads. */
"use strict";
(() => {
  const paise = text => Math.round(Number(String(text).replace(/[₹,\s]/g, "")) * 100) || 0;

  /* One open question at a time, so a form is not sent for another act than the one that was read last. */
  document.addEventListener("toggle", event => {
    const one = event.target;
    if (!one.open || !one.classList.contains("of-more")) return;
    for (const other of one.parentElement.querySelectorAll("details.of-more[open]")) if (other !== one) other.open = false;
  }, true);

  /* "Other" needs a few words of one's own. */
  document.addEventListener("change", event => {
    if (event.target.name !== "reason") return;
    const words = event.target.form.querySelector("input[name=text]");
    words.required = event.target.value === "other";
    if (words.required) words.focus();
  });

  /* Money kept from an earlier trip lowers what is paid now; paying less than what is left asks why. */
  for (const form of document.querySelectorAll("form[data-pay]")) {
    const left = paise(form.dataset.pay), amount = form.elements.amount, less = form.querySelector("[data-less]");
    const kept = () => [...form.querySelectorAll("input[name=use]:checked")].reduce((sum, one) => sum + paise(one.dataset.amount), 0);
    const look = () => {
      const some = paise(amount.value) + kept() < left;
      less.hidden = !some;
      for (const one of form.querySelectorAll("input[name=reason]")) { one.required = some; if (!some) one.checked = false; }
      if (!some) { form.elements.text.required = false; form.elements.text.value = ""; }
    };
    form.addEventListener("change", event => {
      if (event.target.name === "use") amount.value = String(Math.max(0, left - kept()) / 100);
      look();
    });
    amount.addEventListener("input", look);
    look();
  }

  /* Fields of the rate form that belong to another kind of rate are put away. */
  for (const form of document.querySelectorAll("form[data-kinds]")) {
    const look = () => {
      const kind = (form.querySelector("input[name=kind]:checked") || {}).value;
      for (const part of form.querySelectorAll("[data-for]")) part.hidden = Boolean(kind) && !part.dataset.for.split(" ").includes(kind);
    };
    form.addEventListener("change", look);
    look();
  }

  /* Accept, reject and undo of one expense change only its own lines: the photos of the others stay as they are. */
  document.addEventListener("submit", async event => {
    const form = event.target, place = form.closest("[data-answer]");
    if (!("quick" in form.dataset) || !place || !window.fetch) return;
    event.preventDefault();
    if (place.classList.contains("of-busy")) return;
    const data = new FormData(form);
    data.append("quick", "1");
    place.classList.add("of-busy");
    let text = document.getElementById("office").dataset.lost;
    try {
      const answer = await fetch(form.action, {method: "POST", body: data, credentials: "same-origin"}), got = await answer.json();
      if (answer.ok) {
        for (const [name, html] of Object.entries(got.parts)) document.getElementById(name).innerHTML = html;
        const next = document.getElementById(got.next);
        if (data.get("act") !== "undo" && next) {
          next.scrollIntoView({block: "start"});
          const button = next.querySelector("button, summary");
          if (button) button.focus({preventScroll: true});
        }
        text = "";
      } else if (got.text) text = got.text;
    } catch (lost) { /* no network, or signed out: the text says so */ }
    place.classList.remove("of-busy");
    for (const old of place.querySelectorAll(".bad")) old.remove();
    if (text) {
      const say = document.createElement("p");
      say.className = "say bad";
      say.setAttribute("role", "alert");
      say.textContent = text;
      place.prepend(say);
    }
  });
})();
