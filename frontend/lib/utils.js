import { clsx } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs) {
  return twMerge(clsx(inputs));
}

/** Pull a human-readable message out of an Axios error from our API. */
export function apiErrorMessage(error, fallback = "Something went wrong. Please try again.") {
  const data = error?.response?.data;
  if (!error?.response) return "Cannot reach the server. Check your connection.";
  if (data?.code === "validation_error" && data.errors?.length) return data.errors[0].message;
  return data?.detail || fallback;
}

/** Map backend 422 field errors onto react-hook-form fields. Returns true if any were mapped. */
export function applyFieldErrors(error, setError) {
  const errs = error?.response?.data?.errors;
  if (!errs?.length) return false;
  let mapped = false;
  for (const e of errs) {
    if (e.field) {
      setError(e.field, { type: "server", message: e.message.replace(/^Value error, /, "") });
      mapped = true;
    }
  }
  return mapped;
}
