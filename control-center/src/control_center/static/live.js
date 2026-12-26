// Keep the parts marked data-live up to date without reloading the page.
const parts = () => [...document.querySelectorAll("[data-live]")];

async function update() {
  if (document.hidden || parts().length === 0) return;
  try {
    const response = await fetch(location.pathname, { headers: { Accept: "text/html" } });
    if (!response.ok) return;
    const fresh = new DOMParser().parseFromString(await response.text(), "text/html");
    for (const part of parts()) {
      const next = fresh.getElementById(part.id);
      const busy = part.contains(document.activeElement) || part.matches(":hover");
      if (next && next.innerHTML !== part.innerHTML && !busy) part.innerHTML = next.innerHTML;
    }
    document.body.classList.remove("offline");
  } catch {
    document.body.classList.add("offline");
  }
}

setInterval(update, 3000);

// Ask before stopping everything, and prevent sending a form twice.
document.addEventListener("submit", (event) => {
  const button = event.submitter;
  if (!button) return;
  if (button.dataset.sure && button.dataset.asked !== "yes") {
    event.preventDefault();
    button.dataset.asked = "yes";
    button.textContent = button.dataset.sure;
    return;
  }
  setTimeout(() => (button.disabled = true));
});
