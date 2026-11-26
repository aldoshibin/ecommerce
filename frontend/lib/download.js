import api from "@/lib/api";

/** Download a protected file (sent with the in-memory access token) and save it under the server's file name. */
export async function downloadFile(url, fallbackName = "download") {
  const r = await api.get(url, { responseType: "blob", timeout: 60000 });
  const cd = r.headers["content-disposition"] || "";
  const name = /filename="?([^";]+)"?/.exec(cd)?.[1] || fallbackName;
  const href = URL.createObjectURL(r.data);
  const a = document.createElement("a");
  a.href = href;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(href), 1000);
  return name;
}
