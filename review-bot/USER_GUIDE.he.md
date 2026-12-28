<div dir="rtl">

# בוט לבדיקת קוד: מדריך למשתמש

[English](USER_GUIDE.md)

## הוספה למאגר שלך

1. במאגר נכנסים ל-**Settings → Secrets and variables → Actions** ומוסיפים `ANTHROPIC_API_KEY`. בלי מפתח פועלים רק הכללים הקבועים. למפתח של OpenRouter משתמשים ב-`openrouter-api-key` במקום `anthropic-api-key`.
2. יוצרים את הקובץ `.github/workflows/review.yml`:

<div dir="ltr">

```yaml
name: Review bot
on:
  pull_request:
    types: [labeled, synchronize]
permissions:
  contents: read
  pull-requests: write
jobs:
  review:
    if: contains(github.event.pull_request.labels.*.name, 'ai-review')
    runs-on: ubuntu-latest
    steps:
      - uses: FarajGanem/bots-portfolio/review-bot@main
        with:
          anthropic-api-key: ${{ secrets.ANTHROPIC_API_KEY }}
```

</div>

3. יוצרים תווית בשם `ai-review` ומוסיפים אותה ל-pull request. הביקורת מופיעה בסוף הריצה, ושוב אחרי כל commit חדש.

בצוות כדאי להחליף את `@main` במזהה של commit, כדי שהבוט ישתנה רק כשאתם מחליטים.

| אפשרות תחת `with` | משמעות | ברירת מחדל |
|---|---|---|
| `max-comments` | מספר ההערות המרבי בביקורת | 10 |
| `fail-on` | הבדיקה נכשלת ברמה `high`, `medium` או `low` | אף פעם |
| `model` | מודל Claude | `claude-opus-5-6` |

## שימוש במחשב שלך

מעתיקים את `.env.example` ל-`.env` וממלאים את מה שצריך.

| פקודה | מה היא עושה |
|---|---|
| `review-bot local --base main` | בודקת את השינויים שלך, גם לפני commit |
| `review-bot patch change.patch --output review.md` | בודקת קובץ diff וכותבת דוח |
| `review-bot pr owner/name 12 --dry-run` | מציגה ביקורת על pull request בלי לפרסם |
| `review-bot pr owner/name 12` | מפרסמת את הביקורת |
| `review-bot watch --repos owner/name --label ai-review` | ממשיכה לחפש pull requests לבדיקה |

שלוש הפקודות האחרונות דורשות `GITHUB_TOKEN`. בלי `--label`, הפקודה `watch` בודקת כל pull request פתוח שאינו טיוטה.

## איך קוראים ביקורת

| סימן | משמעות |
|---|---|
| 🔴 high | בעיית אבטחה, מידע שגוי או אבוד, או קריסה בשימוש רגיל |
| 🟡 medium | משתבש במצבים מסוימים |
| ⚪ low | פגם קטן אבל אמיתי |

אם יש בהערה תיקון מוצע, GitHub מציג כפתור להחלה שלו. כדאי לקרוא אותו קודם, כי הבוט לא הריץ אותו.

"No problems found" אינו אישור. המשמעות היא שהבוט לא ראה בעיה שהוא יכול להוכיח.

## מה הבוט יודע לעשות

- לקרוא כל שפת תכנות כש-Claude מחובר. הכללים הקבועים מכסים Python, מעט JavaScript, וסודות וקונפליקטים בכל קובץ.
- לקרוא את כל הקובץ סביב השינוי, עד 40,000 תווים. בקבצים גדולים יותר הוא קורא רק את סביבת השינוי.
- לחלק pull request גדול לכמה בקשות.

## מה הבוט לא יודע לעשות

- **להחליף בודק אנושי.** הוא לא יודע למה עשית את השינוי ולא שופט תכנון.
- **לראות קבצים שלא השתנו.** אם השינוי שובר קוד בקובץ אחר, הוא לא ישים לב.
- **להריץ קוד או בדיקות.**
- **להגיב על pull request שמגיע מ-fork.** במקרה כזה GitHub לא מעביר סודות ונותן הרשאת קריאה בלבד. אל תעברו ל-`pull_request_target` כדי לעקוף זאת בלי להכיר את הסיכונים.
- **לקרוא קבצים בינאריים, קבצים שנוצרו אוטומטית, או קבצים גדולים ש-GitHub לא מציג את השינויים בהם.** הביקורת מציינת מה הוא לא הצליח לקרוא.
- **למצוא כל סוד.** הוא מכיר מבנים נפוצים של מפתחות ושמות כמו `password`. כדאי להפעיל גם את secret scanning של GitHub.

במצב `patch` הקובץ המלא לא זמין, ולכן הכללים של Python לא פועלים.

## פרטיות ועלות

- כש-Claude מחובר, הקבצים שהשתנו, הכותרת והתיאור נשלחים אל Claude API. מודל ברירת המחדל, Claude Opus 5.6, מחייב שמירת נתונים ל-30 יום אצל Anthropic. צריך לוודא שמותר לשלוח את הקוד שלכם.
- ביקורת היא בקשה אחת בתשלום, ועוד אחת אם יש ממצאים לבדוק. pull request גדול דורש יותר. התווית משאירה את השליטה בעלות אצלכם.
- אם מגדירים `DATABASE_FILE`, הבוט שומר יומן ביקורות עם מספרים וקישורים, בלי קוד.

</div>
