// GSTIN checks, mirroring backend app/core/settings_registry.py::gstin_problem (the server always re-checks).
const CHARS = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ";
export const GSTIN_EXAMPLE = "29ABCDE1234F1ZW";
const STATE_CODES = new Set([...Array.from({ length: 38 }, (_, i) => String(i + 1).padStart(2, "0")), "97"]);

function checksumOk(v) {
  let total = 0;
  for (let i = 0; i < 14; i++) {
    const p = CHARS.indexOf(v[i]) * (i % 2 === 0 ? 1 : 2);
    total += Math.floor(p / 36) + (p % 36);
  }
  return CHARS[(36 - (total % 36)) % 36] === v[14];
}

/** Returns a message explaining what is wrong, or null when the GSTIN is valid. */
export function gstinProblem(value) {
  const v = String(value ?? "").trim().toUpperCase();
  if (v.length !== 15) return `GSTIN must be exactly 15 characters (you entered ${v.length}), e.g. ${GSTIN_EXAMPLE}`;
  if (!/^[0-9A-Z]{15}$/.test(v)) return "GSTIN can only contain letters and digits";
  if (!/^\d{2}$/.test(v.slice(0, 2)) || !STATE_CODES.has(v.slice(0, 2))) return "The first 2 characters must be a state code, e.g. 29 for Karnataka";
  if (!/^[A-Z]{5}\d{4}[A-Z]$/.test(v.slice(2, 12))) return "Characters 3–12 must be the PAN: 5 letters, 4 digits, 1 letter (e.g. ABCDE1234F)";
  if (v[12] === "0") return "The 13th character must be 1–9 or a letter";
  if (v[13] !== "Z") return `The 14th character of a GSTIN is always Z (you have ${v[13]})`;
  if (!checksumOk(v)) return "The last character (check digit) doesn't match the rest — please re-check the number";
  return null;
}
