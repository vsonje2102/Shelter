/* "New" on the first page, for trips where something happened since this person last opened them. Kept in this browser only, for
   each person apart. When somebody comes to the first page of a browser for the first time, nothing is called new. */
(function () {
  "use strict";

  var me = (document.getElementById("tm-keep") || {dataset: {}}).dataset.person, trip = document.getElementById("tm-seen");
  if (!me) return;
  var NAME = "travel-seen:" + me, HOME = "home";

  function look() {
    try {
      var seen = JSON.parse(localStorage.getItem(NAME) || "{}"), first = !seen[HOME];
      if (trip) seen[trip.dataset.trip] = +trip.dataset.event;
      else {
        Array.prototype.forEach.call(document.querySelectorAll("[data-news]"), function (one) {
          var key = one.dataset.news, event = +one.dataset.event;
          if (first && !seen[key]) seen[key] = event;
          one.querySelector(".tag").hidden = (seen[key] || 0) >= event;
        });
        seen[HOME] = 1;
      }
      localStorage.setItem(NAME, JSON.stringify(seen));
    } catch (error) { /* a browser that keeps nothing calls nothing new */ }
  }

  window.addEventListener("pageshow", look);      // also when the back key brings the page back
})();
