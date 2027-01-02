// Included only in the installer smoke build.
function visible(selector, label) {
  const element = document.querySelector(selector);
  if (!element || (label && element.textContent.trim() !== label)) return null;
  for (let parent = element; parent; parent = parent.parentElement) {
    if (getComputedStyle(parent).opacity === "0") return null;
  }
  const { x, y, width, height } = element.getBoundingClientRect();
  if (document.visibilityState === "visible" && width && height &&
      element.contains(document.elementFromPoint(x + width / 2, y + height / 2))) {
    return element;
  }
  return null;
}

async function waitFor(assertion) {
  const deadline = performance.now() + 18_000;
  while (performance.now() < deadline) {
    const result = assertion();
    if (result) return result;
    await new Promise((resolve) => setTimeout(resolve, 100));
  }
  throw new Error("Counter sign-in check timed out");
}

const form = ".counter-desktop-signin";
await waitFor(() => visible(`${form} h1`, "Đăng nhập quầy bán hàng"));
const email = await waitFor(() => visible(`${form} input[type="email"]`));
const password = await waitFor(() => visible(`${form} input[type="password"]`));
const submit = await waitFor(() => visible(`${form} button[type="submit"]`, "Đăng nhập"));
email.value = "installer-smoke@example.test";
password.value = "invalid-test-password";
submit.click();

await waitFor(() => visible('[role="alert"]', "Email hoặc mật khẩu không đúng."));
await waitFor(() => visible(`${form} h1`, "Đăng nhập quầy bán hàng"));
if (email.value || password.value) throw new Error("Rejected login left values in the form");
await window.__TAURI__.core.invoke("counter_request", {
  path: "/logout", method: "POST", body: null, saleKey: null,
});
