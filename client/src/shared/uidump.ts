// uiautomator dump 的 XML 解析（无第三方依赖，可在测试中直接使用）
import type { UIElement } from "./types";

export function parseBounds(bounds: string): [number, number, number, number] {
  const m = [...bounds.matchAll(/\[(\d+),(\d+)\]/g)];
  if (m.length >= 2) {
    return [Number(m[0][1]), Number(m[0][2]), Number(m[1][1]), Number(m[1][2])];
  }
  return [0, 0, 0, 0];
}

function attr(tag: string, name: string): string {
  const m = tag.match(new RegExp(`${name}="([^"]*)"`));
  return m ? m[1] : "";
}

/**解析 uiautomator dump 输出的 <node ...> 列表。*/
export function parseUiDump(xml: string): UIElement[] {
  const out: UIElement[] = [];
  const re = /<node\b[^>]*>/g;
  let m: RegExpExecArray | null;
  let index = 0;
  while ((m = re.exec(xml)) !== null) {
    const tag = m[0];
    out.push({
      index: index++,
      text: attr(tag, "text"),
      desc: attr(tag, "content-desc"),
      rid: attr(tag, "resource-id"),
      cls: attr(tag, "class"),
      pkg: attr(tag, "package"),
      bounds: parseBounds(attr(tag, "bounds")),
      clickable: attr(tag, "clickable") === "true",
      checkable: attr(tag, "checkable") === "true",
      checked: attr(tag, "checked") === "true",
    });
  }
  return out;
}

/**观察摘要：给本地/云端 LLM 的屏幕文本（元素中心坐标 + 文本）。*/
export function elementsSummary(elements: UIElement[], maxLines = 60): string {
  const lines: string[] = [];
  for (const e of elements.slice(0, maxLines)) {
    if (!e.text && !e.desc && !e.rid) continue;
    const cx = Math.round((e.bounds[0] + e.bounds[2]) / 2);
    const cy = Math.round((e.bounds[1] + e.bounds[3]) / 2);
    lines.push(`[${e.index}] text=${e.text} desc=${e.desc} rid=${e.rid} 中心=(${cx},${cy})${e.clickable ? " 可点击" : ""}`);
  }
  return lines.join("\n");
}
