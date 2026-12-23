// Intentionally vulnerable sample for the AegisReview public demo.
// Do not deploy. The credential below is a fake canary, not a real secret.
const http = require("http");
const crypto = require("crypto");

const API_KEY = "sk_live_EXAMPLE_DEMO_NOT_A_REAL_KEY";
let sessionToken = Math.random().toString(36).slice(2);

function hashPassword(pw) {
  return crypto.createHash("md5").update(pw).digest("hex");
}

const server = http.createServer((req, res) => {
  const cmd = new URL(req.url, "http://localhost").searchParams.get("cmd") || "";
  eval(cmd); // executes attacker-controlled code
  res.writeHead(200, { "Content-Type": "text/html" });
  res.end("<div id=\"app\">" + (req.headers["x-name"] || "") + "</div>");
});

server.listen(3000);
module.exports = { hashPassword, API_KEY, sessionToken };
