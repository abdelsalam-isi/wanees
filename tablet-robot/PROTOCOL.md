# بروتوكول سيلينا — التابلت ↔ السيرفر ↔ الجسم

## المبدأ
- التابلت يبعت **أحداث وملخصات**، مش قراءات خام ولا بث مفتوح.
- السيرفر يبعت **نية**، مش تحكم مباشر في هاردوير.
- الجسم (ESP32) يستقبل نية حركة بعمر قصير، وأمانه محلي (v4): heartbeat وقف = وقوف، بامبر/حافة/ميل = وقوف فوري، E-stop هاردوير.
- كل رسالة فيها `type` و`device` ووقت. أوامر الحركة والبيت موقعة بمفتاح جهاز وصلاحيتها ثواني.

## التابلت → السيرفر
```json
{"type":"event","device":"tab-a7","t":"2026-12-20T00:10:00Z","ev":"presence","detail":"motion 4.2%"}
{"type":"event","device":"tab-a7","t":"...","ev":"voice","detail":"rms 0.061"}
{"type":"event","device":"tab-a7","t":"...","ev":"clap","detail":"peak 0.91"}
{"type":"event","device":"tab-a7","t":"...","ev":"impact","detail":"27.3 m/s²"}
{"type":"event","device":"tab-a7","t":"...","ev":"sleep","detail":"camera+mic off"}
{"type":"telemetry","device":"tab-a7","battery":78,"charging":true,"light":42,
 "presence":true,"motionPct":4.2,"rms":0.061,"alpha":123,"beta":80,"gamma":2,
 "lat":null,"lon":null,"emotion":"happy","sleeping":false}
{"type":"snapshot","device":"tab-a7","t":"...","jpeg":"<base64 عند الطلب بس>"}
{"type":"heard","device":"tab-a7","t":"...","text":"يا سيلينا نامي","local":true}
```

أحداث معرّفة: `started, camera, mic, presence, voice, clap, impact, touch, heard,
snapshot, sleep, wake, online, offline, location, battery-low, charging, dark, bright, command`.
`battery-low` عند 20% و10%، و`dark/bright` لما إضاءة الأوضة تعدي عتبة وتثبت.

## السيرفر → التابلت (نية)
```json
{"type":"emotion","value":"happy","msg":"أنا مبسوطة"}
{"type":"speak","clip":"hello","text":"أهلاً يا عبدالسلام"}
{"type":"sleep"}
{"type":"wake"}
{"type":"vibrate","ms":200}
{"type":"snapshot-request"}
{"type":"look","direction":"left|right|center"}
{"type":"home","target":"light-living","action":"on"}
```
أوامر الأمان المحلية («قفي/استني/نامي») تتنفذ على التابلت فورًا من غير انتظار السيرفر، والسيرفر يعرف بعدها كحدث.

## السيرفر/التابلت → الجسم (ESP32)
```json
{"type":"move-intent","device":"body-01","ttl_ms":800,"v":0.20,"omega":0.0,"sig":"..."}
{"type":"stop","device":"body-01","sig":"..."}
{"type":"charge","device":"body-01","tablet_battery":78,"sig":"..."}
```
- `v` سرعة خطية م/ث (حد أقصى 0.25 جوه الأوض)، `omega` دوران. مفيش PWM في الرسائل أبدًا.
- الـESP32 يرفض أي نية منتهية أو من غير توقيع، ويقف لو الـheartbeat وقف 0.5–1 ثانية.
- الشحن: فصل عند 80% ووصل عند 65–70% حسب بطارية التابلت؛ لو النسبة ما وصلتش، الافتراضي فصل بعد مهلة.

## النقل
- دلوقتي (بروتوتايب): WebSocket اختياري بـ`?ws=wss://...` — أحداث وtelemetry كل ثانيتين، وأوامر نية نازلة.
- الأصلي: WebSocket دائم من خدمة أمامية + إعادة اتصال تلقائية + MQTT بديل لو احتجنا أجهزة بيت كتير.
- محلي الأول: على واي فاي البيت. من بره البيت: حالة وتحكم بيت بس، مفيش حركة جسم.
