"use strict";
// Turns the first sheet of an Excel file into CSV, here in the browser (ADR-060). The server only ever gets CSV, so it
// never has to unpack anybody's zip file. An .xlsx is a zip of XML files; the browser can read both without a library.
window.readWorkbook = async function (file) {
  const LIMIT = 200 * 1024 * 1024; // unpacked: a small file can hold gigabytes
  const sorry = (why) => new Error(why + " In Excel or Google Sheets, choose Download or Save as CSV, and add that file.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  const view = new DataView(bytes.buffer);
  if (view.byteLength < 22 || view.getUint32(0, true) !== 0x04034b50) throw sorry("That Excel file is an old kind, locked with a password, or damaged.");
  if (!window.DecompressionStream) throw sorry("This browser can't open Excel files.");

  let end = view.byteLength - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw sorry("That Excel file is damaged.");
  const parts = new Map();
  let at = view.getUint32(end + 16, true);
  for (let n = view.getUint16(end + 10, true); n > 0 && at + 46 <= view.byteLength; n--) {
    const name = new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + view.getUint16(at + 28, true)));
    parts.set(name, { how: view.getUint16(at + 10, true), size: view.getUint32(at + 20, true), start: view.getUint32(at + 42, true) });
    at += 46 + view.getUint16(at + 28, true) + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }

  async function xml(name) {
    const p = parts.get(name);
    if (!p) return null;
    const from = p.start + 30 + view.getUint16(p.start + 26, true) + view.getUint16(p.start + 28, true);
    let stream = new Blob([bytes.subarray(from, from + p.size)]).stream();
    if (p.how === 8) stream = stream.pipeThrough(new DecompressionStream("deflate-raw"));
    const reader = stream.getReader(), text = new TextDecoder(), out = [];
    for (let size = 0; ;) {
      const { done, value } = await reader.read();
      if (done) break;
      size += value.length;
      if (size > LIMIT) { reader.cancel(); throw sorry("That Excel file is too large."); }
      out.push(text.decode(value, { stream: true }));
    }
    const doc = new DOMParser().parseFromString(out.join(""), "application/xml");
    if (doc.getElementsByTagName("parsererror").length) throw sorry("That Excel file is damaged.");
    return doc;
  }
  const all = (node, tag) => (node ? [...node.getElementsByTagNameNS("*", tag)] : []);

  const book = await xml("xl/workbook.xml"), links = await xml("xl/_rels/workbook.xml.rels");
  const sheets = all(book, "sheet").filter((s) => !s.getAttribute("state") || s.getAttribute("state") === "visible");
  if (!sheets.length) throw sorry("Couldn't find a sheet in that Excel file.");
  const id = [...sheets[0].attributes].find((a) => a.localName === "id" && a.name !== "sheetId");
  const link = all(links, "Relationship").find((r) => id && r.getAttribute("Id") === id.value);
  const target = link ? link.getAttribute("Target") : "worksheets/sheet1.xml";
  const sheet = await xml(target.startsWith("/") ? target.slice(1) : "xl/" + target);
  if (!sheet) throw sorry("Couldn't find a sheet in that Excel file.");

  const strings = all(await xml("xl/sharedStrings.xml"), "si").map((si) => all(si, "t").filter((t) => t.parentNode.localName !== "rPh").map((t) => t.textContent).join(""));
  // Excel keeps a date as a count of days; only the cell's style says it is one.
  const styles = await xml("xl/styles.xml");
  const custom = new Map(all(styles, "numFmt").map((f) => [f.getAttribute("numFmtId"), f.getAttribute("formatCode") || ""]));
  const formats = all(all(styles, "cellXfs")[0], "xf").map((x) => {
    const n = x.getAttribute("numFmtId") || "0", code = (custom.get(n) || "").replace(/"[^"]*"|\[[^\]]*\]|\\./g, "");
    return { date: custom.has(n) ? /[dy]/i.test(code) || /mmm/i.test(code) : (n >= 14 && n <= 17) || n === "22", percent: n === "9" || n === "10" || code.includes("%") };
  });
  const props = all(book, "workbookPr")[0];
  const epoch = props && /^(1|true)$/.test(props.getAttribute("date1904") || "") ? Date.UTC(1904, 0, 1) : Date.UTC(1899, 11, 30);

  function value(c) {
    const type = c.getAttribute("t"), v = all(c, "v")[0];
    if (type === "inlineStr") return all(c, "t").map((t) => t.textContent).join("");
    if (!v) return "";
    const raw = v.textContent;
    if (type === "s") return strings[Number(raw)] || "";
    if (type === "b") return raw === "1" ? "TRUE" : "FALSE";
    if (type === "str" || type === "e" || type === "d") return raw;
    const f = formats[Number(c.getAttribute("s") || 0)] || {};
    if (f.date && Number(raw) >= 1) return new Date(epoch + Math.floor(Number(raw) + 1e-6) * 86400000).toISOString().slice(0, 10);
    if (f.percent) return Number((Number(raw) * 100).toPrecision(12)) + "%";
    return raw;
  }

  const rows = [];
  let width = 0;
  for (const r of all(sheet, "row")) {
    const cells = [];
    for (const c of all(r, "c")) {
      const ref = /^[A-Z]+/.exec(c.getAttribute("r") || "");
      const col = ref ? [...ref[0]].reduce((n, ch) => n * 26 + ch.charCodeAt(0) - 64, 0) - 1 : cells.length;
      const text = value(c);
      if (text !== "" && col < 500) cells[col] = text;
    }
    if (cells.length) { rows.push(cells); width = Math.max(width, cells.length); }
  }
  const quote = (t) => (/[",\r\n]/.test(t) ? '"' + t.replace(/"/g, '""') + '"' : t);
  const csv = rows.map((r) => Array.from({ length: width }, (_, i) => quote(r[i] === undefined ? "" : r[i])).join(",")).join("\n");
  const note = all(book, "sheet").length > 1 ? `Read the first sheet, '${sheets[0].getAttribute("name")}'.` : "";
  return { csv: new File([csv], file.name, { type: "text/csv" }), note };
};
