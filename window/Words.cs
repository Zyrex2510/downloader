// What the window itself says. Everything else that people read comes from the page.
using System.Globalization;
using System.IO;

sealed class Words
{
    public string GettingReady, OnlyOnce, MadeBy;                // the very first start
    public string Stopped, NothingLost, NotStarted, WillRepair;  // the question after a crash
    public string Damaged, DiskFull, StartAgain, Close;
    public string Needs64Bit, HasToClose;                        // message boxes

    static readonly Words English = new Words
    {
        GettingReady = "Getting ready",
        OnlyOnce = "This only happens once.",
        MadeBy = "Made by Zyrex",
        Stopped = "Downloader stopped working",
        NothingLost = "Files you have already saved are not affected.",
        NotStarted = "Downloader did not start",
        WillRepair = "Starting it again also repairs its files.",
        Damaged = "This copy of Downloader.exe is damaged. Please download it again.",
        DiskFull = "There is not enough space on the disk. Free about 400\u00a0MB, then start it again.",
        StartAgain = "Start again",
        Close = "Close",
        Needs64Bit = "Downloader needs a 64-bit version of Windows 10 or 11.",
        HasToClose = "Downloader ran into a problem and has to close.",
    };

    static readonly Words Russian = new Words
    {
        GettingReady = "Подготовка к работе",
        OnlyOnce = "Это нужно только один раз.",
        MadeBy = "Автор: Zyrex",
        Stopped = "Downloader перестал работать",
        NothingLost = "Уже сохранённые файлы не пострадали.",
        NotStarted = "Downloader не запустился",
        WillRepair = "При повторном запуске его файлы восстановятся.",
        Damaged = "Этот файл Downloader.exe повреждён. Скачайте его ещё раз.",
        DiskFull = "На диске не хватает места. Освободите около 400\u00a0МБ и запустите снова.",
        StartAgain = "Запустить снова",
        Close = "Закрыть",
        Needs64Bit = "Для Downloader нужна 64-разрядная версия Windows 10 или 11.",
        HasToClose = "Произошла ошибка, и Downloader придётся закрыть.",
    };

    static readonly Words Uzbek = new Words
    {
        GettingReady = "Tayyorlanmoqda",
        OnlyOnce = "Bu faqat bir marta kerak boʻladi.",
        MadeBy = "Muallif: Zyrex",
        Stopped = "Downloader ishlashdan toʻxtadi",
        NothingLost = "Saqlab olingan fayllaringiz joyida.",
        NotStarted = "Downloader ishga tushmadi",
        WillRepair = "Qayta ochilganda uning fayllari tiklanadi.",
        Damaged = "Downloader.exe faylining bu nusxasi buzilgan. Uni qaytadan yuklab oling.",
        DiskFull = "Diskda joy yetarli emas. Taxminan 400\u00a0MB joy boʻshating va qayta oching.",
        StartAgain = "Qayta ochish",
        Close = "Yopish",
        Needs64Bit = "Downloader uchun Windows 10 yoki 11 ning 64 bitli versiyasi kerak.",
        HasToClose = "Xatolik yuz berdi, Downloader yopiladi.",
    };

    /// In the language of the settings, before that in the one Windows is shown in. It can change while the program runs.
    public static Words Now
    {
        get
        {
            JsonObject settings = JsonObject.ReadFile(Path.Combine(Folders.Data, "settings.json"));
            string language = settings.Text("language") ?? CultureInfo.CurrentUICulture.TwoLetterISOLanguageName;
            return language == "ru" ? Russian : language == "uz" ? Uzbek : English;
        }
    }
}
