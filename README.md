# BrailleMath

**O'zbekcha** · [Русский](#русский) · [English](#english)

Matematik formulalarni va aralash matnni Brayl yozuviga (.brf) aylantiruvchi Windows dasturi.

### Qanday ishlaydi

- **Formula:** rasm → Gemini (LaTeX) → foydalanuvchi tahriri → MathCAT (Nemeth kodi) → .brf fayl
- **Oddiy matn:** matn → o'zbek lotin Brayl jadvali → .brf fayl

Matnda formulalar `$...$` belgisi ichida yoziladi.

### Talablar

- Windows
- Python 3.11 (64-bit) dastur uchun
- Python 3.11 (32-bit) MathCAT ishlashi uchun
- Gemini API kaliti

### O'rnatish

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### Gemini API kaliti

Kalitni kodga yozmang. Ikki usuldan birini tanlang:

1. Dastur ichida: Sozlamalar → Gemini. "Eslab qolish" belgilansa, kalit Windows Credential Manager da saqlanadi.
2. Muhit o'zgaruvchisi orqali:
   ```
   setx GEMINI_API_KEY "kalitingiz"
   ```
   Terminalni qayta oching.

### Ishga tushirish

```
python main.py
```

### Exe fayl yasash

```
pyinstaller --noconsole --onefile --name BrailleMath --icon BrailleMath.ico --collect-all customtkinter --collect-data certifi --add-data "braille_letters.json;." main.py
```

### Ma'lumot

- Gemini formulani noto'g'ri o'qishi mumkin. Natijani har doim asl rasm bilan solishtiring.
- O'zbek Brayl jadvali (`braille_letters.json`) mutaxassis tomonidan hali tasdiqlanmagan.
- Sozlamalar fayli (`.formula_ocr.json`) foydalanuvchi papkasida saqlanadi va loyihaga kirmaydi.

---

## Русский

Windows-программа, которая переводит математические формулы и смешанный текст в шрифт Брайля (.brf).

### Как работает

- **Формула:** изображение → Gemini (LaTeX) → правка пользователем → MathCAT (код Nemeth) → файл .brf
- **Обычный текст:** текст → таблица узбекской латинской азбуки Брайля → файл .brf

Формулы в тексте пишутся внутри `$...$`.

### Требования

- Windows
- Python 3.11 (64-bit) для программы
- Python 3.11 (32-bit) для работы MathCAT
- Ключ Gemini API

### Установка

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### Ключ Gemini API

Не записывайте ключ в код. Выберите один из способов:

1. В программе: Настройки → Gemini. Если отмечено «Запомнить», ключ сохраняется в Диспетчере учетных данных Windows.
2. Через переменную окружения:
   ```
   setx GEMINI_API_KEY "ваш_ключ"
   ```
   Затем откройте терминал заново.

### Запуск

```
python main.py
```

### Сборка exe

```
pyinstaller --noconsole --onefile --name BrailleMath --icon BrailleMath.ico --collect-all customtkinter --collect-data certifi --add-data "braille_letters.json;." main.py
```

### Примечания

- Gemini может неверно распознать формулу. Всегда сверяйте результат с исходным изображением.
- Таблица узбекского Брайля (`braille_letters.json`) пока не подтверждена специалистом.
- Файл настроек (`.formula_ocr.json`) хранится в папке пользователя и не входит в проект.

---

## English

A Windows application that converts math formulas and mixed text into Braille (.brf).

### How it works

- **Formula:** image → Gemini (LaTeX) → user edit → MathCAT (Nemeth code) → .brf file
- **Plain text:** text → Uzbek Latin Braille table → .brf file

In text, formulas are written inside `$...$`.

### Requirements

- Windows
- Python 3.11 (64-bit) for the application
- Python 3.11 (32-bit) for MathCAT
- Gemini API key

### Setup

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
```

### Gemini API key

Do not put the key in the code. Choose one of these:

1. In the app: Settings → Gemini. If "Remember" is checked, the key is stored in Windows Credential Manager.
2. Via an environment variable:
   ```
   setx GEMINI_API_KEY "your_key"
   ```
   Then reopen the terminal.

### Run

```
python main.py
```

### Build exe

```
pyinstaller --noconsole --onefile --name BrailleMath --icon BrailleMath.ico --collect-all customtkinter --collect-data certifi --add-data "braille_letters.json;." main.py
```

### Notes

- Gemini may misread a formula. Always compare the result with the original image.
- The Uzbek Braille table (`braille_letters.json`) has not yet been verified by a specialist.
- The settings file (`.formula_ocr.json`) is stored in the user's folder and is not part of the project.