// Intentionally vulnerable browser snippet for the AegisReview public demo.
const el = document.getElementById("app");
el.innerHTML = location.hash.slice(1); // unsanitised DOM XSS sink

function greet(name) {
  document.write("Hello " + name);
}

export { greet };
