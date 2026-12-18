# car-electrics-diagnostic — مساعد تشخيص كهرباء سيارات

**Developer / المطور: Zeraig Amine** · Version 1.0.0 · License: MIT

أداة Python 3 (مكتبة قياسية فقط، بلا شبكة) لحسابات كهرباء السيارات 12V
وقوائم فحص مرتبة بالقياسات. كل القيم المرجعية مؤشرات عامة تقريبية لأنظمة
12V الشائعة، وليست مواصفات مصنّع لموديل معين — راجع دليل صيانة السيارة.

A Python 3 tool (standard library only, no network) for 12 V car-electrics
calculations and ordered, measurement-based diagnostic checklists. All
reference values are generic approximate indicators, not manufacturer
specifications for any specific model.

## الميزات / Features

- **هبوط الجهد في سلك** — من التيار والطول والمقطع والمعدن
  (نحاس: مقاومية 0.0175 Ω·mm²/m، ألمنيوم: 0.0282 Ω·mm²/m عند ~20°C)،
  مع خيار احتساب سلك العودة (`--round-trip`).
- **تسرب التيار أثناء الوقوف** — من تيار التسرب (mA) وسعة البطارية (Ah):
  الاستهلاك اليومي، نسبة التفريغ اليومية، وتقدير أيام الصمود
  (الافتراضي: 50% من السعة قابلة للاستعمال). مؤشر عام: كثير من السيارات
  الحديثة تستقر دون ~50 mA بعد نوم الوحدات.
- **حالة بطارية 12V من جهد الراحة** — جدول تقريبي موثق لبطارية رصاص
  مغمورة مرتاحة بلا حمل (12.73V ≈ 100%، 12.50V ≈ 80%، 12.11V ≈ 50%)
  مع استيفاء خطي بين النقاط.
- **قانون أوم** — من أي قيمتين من V/I/R/P.
- **حمل الفيوز** — تيار الحمل من القدرة/الجهد + هامش أمان (افتراضي 25%)
  واختيار أول فيوز قياسي أعلى مناسب من قائمة قياسية.
- **قوائم فحص** (7 خطوات لكل واحدة: ماذا تقيس، القيمة المتوقعة، تفسير
  النتيجة): `no-crank` محرك لا يدور، `charging` مشكلة شحن/مولد،
  `parasitic-drain` تسرب يفرّغ البطارية.
- **تصدير تقرير** نصي أو JSON (`--format` / `--output`) لأي حاسبة أو قائمة.
- **واجهة Tkinter** بسيطة بتبويبات في `gui.py`؛ الـ CLI يعمل دونها تماماً.

## التشغيل / Usage

يتطلب Python 3.9+ فقط، بلا أي حزم خارجية.

```bash
# هبوط الجهد: 10A في سلك نحاسي 5m بمقطع 2.5mm²
python3 car_electrics.py voltage-drop --current 10 --length 5 --area 2.5
# -> resistance_ohm: 0.035, voltage_drop_v: 0.35, power_loss_w: 3.5

# تسرب 200mA على بطارية 60Ah
python3 car_electrics.py parasitic-drain --drain-ma 200 --capacity-ah 60
# -> consumption_ah_per_day: 4.8, estimated_days_to_usable_limit: 6.25

# حالة البطارية من جهد الراحة
python3 car_electrics.py battery-soc --voltage 12.37
# -> state_of_charge_percent: 70

# قانون أوم (أي قيمتين)
python3 car_electrics.py ohm --voltage 12 --resistance 4
# -> current_a: 3, power_w: 36

# فيوز لحمل 120W على 12V، بتقرير JSON محفوظ في ملف
python3 car_electrics.py fuse --power 120 --voltage 12 --format json --output report.json
# -> load_current_a: 10, required_rating_a: 12.5, recommended_fuse_a: 15

# قوائم الفحص
python3 car_electrics.py checklist --list
python3 car_electrics.py checklist no-crank
python3 car_electrics.py checklist charging --format json --output charging.json

# الواجهة الرسومية (اختيارية)
python3 gui.py
# أو: python3 car_electrics.py gui
```

المدخلات الخاطئة (قيم سالبة/صفرية، معدن غير معروف، عدد قيم غير صحيح في
قانون أوم...) تُرفض برسالة خطأ واضحة ورمز خروج 2.

## الاختبارات / Tests

```bash
python3 -m unittest discover -s tests -v
```

27 اختباراً: كل حاسبة بقيم محسوبة يدوياً، رفض المدخلات الخاطئة، اكتمال
قوائم الفحص الثلاث، صحة تقارير JSON/النص، ورموز خروج الـ CLI.

## البنية / Structure

```
car_electrics.py          # الحاسبات + قوائم الفحص + التقارير + CLI
gui.py                    # واجهة Tkinter (تبويبات) — ملف منفصل
tests/test_car_electrics.py
README.md  LICENSE  .gitignore
```

## حدود صريحة / Honest limits

- قيم SoC والمقاومية وحد التسرب وحدود هبوط الجهد مؤشرات عامة تقريبية؛
  الحرارة وعمر البطارية ونوعها (AGM/جل) وأنظمة الشحن الذكية تغيّر النتائج.
- تقدير أيام الصمود يتجاهل التفريغ الذاتي والحرارة وعمر البطارية، فالمدة
  الحقيقية غالباً أقصر.
- الفيوز يحمي السلك: يجب التأكد أن قدرة السلك لا تقل عن قيمة الفيوز؛
  الأداة لا تحسب مقطع السلك المناسب.
- واجهة Tkinter: تبويب هبوط الجهد للنحاس فقط (الألمنيوم متاح في CLI)،
  وتبويب قانون أوم يأخذ V وR (بقية التركيبات في CLI).
