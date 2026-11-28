// 脱敏规则测试（与服务端 phonepilot/privacy.py 同一套规则）
import assert from "node:assert/strict";
import { test } from "node:test";

import {
  desensitizeObj,
  desensitizeText,
  maskApiKey,
  maskEmail,
  maskImei,
  maskIpv4,
  maskMac,
  maskPhone,
  maskValue,
} from "../src/shared/desensitize";
import { parseBounds, parseUiDump } from "../src/shared/uidump";

test("单值遮蔽规则", () => {
  assert.equal(maskPhone("13812345678"), "138****5678");
  assert.equal(maskEmail("someone@example.com"), "s***@example.com");
  assert.equal(maskImei("123456789012345"), "123456*******45");
  assert.equal(maskIpv4("192.168.1.55"), "192.168.1.***");
  assert.equal(maskMac("aa:bb:cc:dd:ee:ff"), "aa:bb:**:**:**:**");
  assert.equal(maskValue("ABC123XYZ9"), "ABC***Z9");
  assert.equal(maskApiKey("sk-1234567890abcdef"), "sk-123***cdef");
  assert.equal(maskApiKey(""), "");
});

test("自由文本脱敏", () => {
  const text = "联系 13812345678 或 foo@bar.com，IMEI 123456789012345，网关 192.168.1.55";
  const out = desensitizeText(text);
  for (const raw of ["13812345678", "foo@bar.com", "123456789012345", "192.168.1.55"]) {
    assert.ok(!out.includes(raw), `${raw} 应被遮蔽`);
  }
  assert.ok(out.includes("138****5678"));
});

test("对象递归脱敏（键名 + 嵌套）", () => {
  const out = desensitizeObj({
    task: "打卡",
    device: { serial: "ABC123XYZ", android_id: "deadbeef", model: "Pixel 7" },
    imei: "123456789012345",
    note: "联系 13812345678",
    steps: [{ action: "type", text: "密码 13812345678" }],
    ok: true,
  }) as Record<string, any>;
  assert.ok(String(out.device.serial).includes("***"));
  assert.ok(!String(out.device.android_id).includes("deadbeef"));
  assert.ok(!String(out.imei).includes("123456789012345"));
  assert.ok(!String(out.note).includes("13812345678"));
  assert.ok(!String(out.steps[0].text).includes("13812345678"));
  assert.equal(out.ok, true);
  assert.equal(out.task, "打卡");
});

test("UI 树解析", () => {
  const xml = `<?xml version="1.0"?><hierarchy><node index="0" text="设置" resource-id="android:id/title" class="android.widget.TextView" package="com.android.settings" content-desc="" bounds="[0,100][540,180]" clickable="true" checkable="false" checked="false"/><node index="1" text="" resource-id="" class="android.widget.Button" package="com.android.settings" content-desc="确定" bounds="[100,300][200,400]" clickable="true" checkable="false" checked="false"/></hierarchy>`;
  const els = parseUiDump(xml);
  assert.equal(els.length, 2);
  assert.equal(els[0].text, "设置");
  assert.equal(els[1].desc, "确定");
  assert.deepEqual(els[1].bounds, [100, 300, 200, 400]);
  assert.deepEqual(parseBounds("[0,100][540,180]"), [0, 100, 540, 180]);
});
