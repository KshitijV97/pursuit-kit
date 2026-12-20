"use strict";

const resume = document.getElementById("resume");
const printButton = document.getElementById("print");
const printStatus = document.getElementById("print-status");

function paginate(source, density = "") {
  resume.replaceChildren();
  resume.classList.toggle("compact", density === "compact");
  resume.classList.toggle("spacious", density === "spacious");
  let sheet;
  let pages = 0;
  let section;
  let article;

  function startPage() {
    sheet = document.createElement("div");
    sheet.className = "sheet";
    resume.append(sheet);
    pages += 1;
    section = null;
    article = null;
  }

  function place(sourceSection, sourceArticle, bullet) {
    if (!section) {
      section = document.createElement("section");
      section.append(sourceSection.querySelector("h2").cloneNode(true));
      sheet.append(section);
    }
    if (!article) {
      article = sourceArticle.cloneNode(true);
      article.querySelector("ul").replaceChildren();
      section.append(article);
    }
    const copy = bullet.cloneNode(true);
    article.querySelector("ul").append(copy);
    return copy;
  }

  startPage();
  sheet.append(source.querySelector("header").cloneNode(true));
  for (const sourceSection of source.querySelectorAll(":scope > section")) {
    section = null;
    for (const sourceArticle of sourceSection.querySelectorAll(":scope > article")) {
      article = null;
      for (const bullet of sourceArticle.querySelectorAll("li")) {
        const copy = place(sourceSection, sourceArticle, bullet);
        if (sheet.scrollHeight <= sheet.clientHeight) continue;
        copy.remove();
        if (!article.querySelector("li")) article.remove();
        if (!section.querySelector("article")) section.remove();
        if (pages === 2) return 0;
        startPage();
        place(sourceSection, sourceArticle, bullet);
        if (sheet.scrollHeight > sheet.clientHeight) return 0;
      }
    }
  }
  return pages;
}

const source = resume.cloneNode(true);
let pages = paginate(source);
if (pages === 2) pages = paginate(source, "spacious") || paginate(source);
if (!pages) pages = paginate(source, "compact");
if (pages) {
  printButton.disabled = false;
  printStatus.textContent = pages === 1 ? "1 page · US Letter" : "2 pages · US Letter";
  printButton.addEventListener("click", () => window.print());
} else {
  resume.replaceChildren(...source.children);
  resume.classList.remove("compact");
  document.body.classList.add("over-page-limit");
  printStatus.textContent = "This resume is longer than two pages. Open an editable copy and shorten or remove a bullet before exporting.";
}
