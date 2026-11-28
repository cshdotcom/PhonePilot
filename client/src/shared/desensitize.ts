// 数据脱敏（与服务端 phonepilot/privacy.py 保持同一套规则）
// 客户端同步任何数据到服务端前，先在这里脱敏；服务端入库前还会再脱敏一次（纵深防御）。

const SENSITIVE_KEY_RE =
  /(imei|meid|imsi|iccid|android_?id|serial|mac|phone|mobile|tel|email|ip(_?addr)?|api_?key|token|secret|password|credential|latitude|longitude|coords?|location|address|bearer)/i;

const KEEP_PREFIX = 3;
const KEEP_SUFFIX = 2;

const RE_PHONE = /(?<!\d)(1[3-9]\d{9})(?!\d)/g;
const RE_EMAIL = /[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}/g;
const RE_IMEI = /(?<!\d)(\d{15})(?!\d)/g;
const RE_IPV4 = /(?<!\d)(\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3})(?!\d)/g;
const RE_MAC = /(?<![0-9A-Fa-f])([0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5})(?![0-9A-Fa-f])/g;

export function maskPhone(v: string): string {
  return v.length >= 8 ? `${v.slice(0, 3)}****${v.slice(-4)}` : "***";
}

export function maskEmail(v: string): string {
  const at = v.indexOf("@");
  if (at <= 0) return "***";
  return `${v.slice(0, 1)}***${v.slice(at)}`;
}

export function maskImei(v: string): string {
  return v.length >= 8 ? `${v.slice(0, 6)}*******${v.slice(-2)}` : "***";
}

export function maskIpv4(v: string): string {
  const parts = v.split(".");
  return [...parts.slice(0, 3), "***"].join(".");
}

export function maskMac(v: string): string {
  const parts = v.split(":");
  return [...parts.slice(0, 2), ...parts.slice(2).map(() => "**")].join(":");
}

export function maskValue(v: string): string {
  if (v.length <= 4) return "***";
  const head = v.slice(0, KEEP_PREFIX);
  const tail = v.length > KEEP_PREFIX + KEEP_SUFFIX ? v.slice(-KEEP_SUFFIX) : "";
  return `${head}***${tail}`;
}

export function maskApiKey(v: string): string {
  if (!v) return "";
  if (v.length <= 10) return "***";
  return `${v.slice(0, 6)}***${v.slice(-4)}`;
}

export function desensitizeText(text: string): string {
  return text
    .replace(RE_IMEI, (_m, g1: string) => maskImei(g1))
    .replace(RE_PHONE, (_m, g1: string) => maskPhone(g1))
    .replace(RE_EMAIL, (m) => maskEmail(m))
    .replace(RE_MAC, (_m, g1: string) => maskMac(g1))
    .replace(RE_IPV4, (_m, g1: string) => maskIpv4(g1));
}

export function isSensitiveKey(key: string): boolean {
  return SENSITIVE_KEY_RE.test(key);
}

type Unknown = Record<string, unknown> | unknown[] | string | number | boolean | null | undefined;

function maskByKey(key: string, value: string): string {
  if (/(phone|mobile|tel)/i.test(key)) return maskPhone(value);
  if (/email/i.test(key)) return maskEmail(value);
  if (/(imei|meid|imsi|iccid)/i.test(key)) return maskImei(value);
  if (/\bmac\b|mac_?addr/i.test(key)) return maskMac(value);
  if (/\bip\b|ip_?addr/i.test(key)) return maskIpv4(value);
  return maskValue(value);
}

export function desensitizeObj(obj: Unknown): Unknown {
  if (Array.isArray(obj)) return obj.map((x) => desensitizeObj(x as Unknown));
  if (obj && typeof obj === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, v] of Object.entries(obj as Record<string, unknown>)) {
      if (v !== null && v !== undefined && typeof v !== "object" && typeof v !== "boolean" && isSensitiveKey(k)) {
        out[k] = maskByKey(k, String(v));
      } else {
        out[k] = desensitizeObj(v as Unknown);
      }
    }
    return out;
  }
  if (typeof obj === "string") return desensitizeText(obj);
  return obj;
}
