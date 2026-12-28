# arabic-font-doctor

[![test](https://github.com/mustashar-dz/arabic-font-doctor/actions/workflows/test.yml/badge.svg)](https://github.com/mustashar-dz/arabic-font-doctor/actions/workflows/test.yml)

A command that tells you whether a font is safe for Arabic text, before your client finds out.

![Reem Kufi with its own خ, where the dot hides beside the lam, and with خ taken from Noto Kufi Arabic](examples/reem-kufi.png)

A character table only says that a letter exists. This tool shapes each letter with HarfBuzz, draws it and looks at the ink, so it also sees a dot that is lost or hidden.

## Use

```bash
pip install git+https://github.com/mustashar-dz/arabic-font-doctor

arabic-font-doctor MyFont.ttf
arabic-font-doctor fonts/*.woff2 --json
```

```
OK     Reem Kufi
         warning  Arabic-Indic digits: missing ٪
         warning  In لخ the dot nearly touches the lam and disappears at small sizes
```

It reads `.ttf`, `.otf`, `.ttc`, `.woff` and `.woff2`. The exit code is 1 when a font has an error, so it can run in CI.

## What it checks

| Check | Level |
|---|---|
| Arabic letters and punctuation are present | error |
| Letters join inside a word | error |
| Letters that differ only by dots look different, in every position | error |
| The dot stays clear of a lam before it (لخ, لغ, لض, لش, لظ) | warning |
| Vowel marks are present and attached to letters | warning |
| Digits, signs, quotes and the ellipsis are present | warning |
| The licence flag allows embedding in documents | warning |
| Latin, Persian and Urdu letters are present | info |
| The natural line is unusually tall | info |

Variable fonts are checked at their lightest, default and heaviest weights.

## Results on common fonts

Files from the Google Fonts repository, checked on 28 December 2026.

| Font | Result | Line height |
|---|---|---|
| Alexandria, Almarai, El Messiri, IBM Plex Sans Arabic, Lalezar, Lateef, Readex Pro, Rubik, Tajawal, Vazirmatn | No warning | normal |
| Amiri | No warning | 1.76 |
| Cairo | No warning | 1.87 |
| Changa | No warning | 1.84 |
| Noto Kufi Arabic | No warning | 1.90 |
| Noto Naskh Arabic | No warning | 1.70 |
| Scheherazade New | No warning | 2.04 |
| Markazi Text | No ٪ sign | normal |
| Reem Kufi | No ٪ sign; dot close to the lam in لخ | normal |
| Aref Ruqaa | Dot close to the lam in لخ | normal |

"No warning" says nothing about beauty or taste. In Aref Ruqaa, a tight dot is part of the Ruqaa style: the warning is about small sizes on a screen.

## Fix one letter without changing the font

Load the single letter from another font and put that font first. The browser takes only خ from it. Letters still join in Chrome; check your other browsers.

```html
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Reem+Kufi:wght@600&display=swap">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Noto+Kufi+Arabic:wght@600&text=%D8%AE&display=swap">
<style>
  h1 { font-family: 'Noto Kufi Arabic', 'Reem Kufi', sans-serif; font-weight: 600; }
</style>
```

## Good to know

- Google Fonts serves each font to browsers in pieces. Check the full file: a piece will report missing Latin letters and signs.
- Only the first font of a `.ttc` collection is checked.
- A warning about dots is a reason to look, not a verdict.

<div dir="rtl">

## بالعربية

أداة تفحص الخط قبل استعماله في نص عربي: هل الحروف كاملة ومتصلة؟ هل النقاط ظاهرة في كل موضع؟ هل التشكيل والأرقام والعلامات موجودة؟ ترسم الأداة كل حرف كما يرسمه المتصفح ثم تفحص شكله، ولا تكتفي بقائمة الحروف.

</div>

## License

MIT. Made by [Mustashar](https://mustashar.org), Algiers. The fonts named here belong to their authors.
