// SPDX-FileCopyrightText: 2026 XiaoLaoHus
// SPDX-License-Identifier: MIT
// Copyright (c) 2026 XiaoLaoHus

#include "BrandMark.hpp"

#include <QAction>
#include <QActionEvent>
#include <QByteArray>
#include <QApplication>
#include <QBoxLayout>
#include <QCoreApplication>
#include <QFileInfo>
#include <QGuiApplication>
#include <QHash>
#include <QIcon>
#include <QLabel>
#include <QLayout>
#include <QList>
#include <QMainWindow>
#include <QMenu>
#include <QMessageBox>
#include <QMouseEvent>
#include <QObject>
#include <QPixmap>
#include <QPointer>
#include <QProxyStyle>
#include <QPushButton>
#include <QScopedValueRollback>
#include <QSet>
#include <QString>
#include <QStringList>
#include <QStyle>
#include <QStyleFactory>
#include <QStylePlugin>
#include <QTabBar>
#include <QTimer>
#include <QtGlobal>
#include <QtLogging>
#include <QWidget>
#include <QWindow>

class LiteCadBrandController : public QObject {
  Q_OBJECT

public:
  explicit LiteCadBrandController(QObject* parent = nullptr) : QObject(parent) {
    QString envVersion = qEnvironmentVariable("LITECAD_VERSION").trimmed();
    if (envVersion.startsWith(QLatin1Char('v'), Qt::CaseInsensitive)) {
      envVersion = envVersion.mid(1).trimmed();
    }
    m_version = envVersion;
    m_active = !m_version.isEmpty() && isMitcadExecutable();
    if (m_active) {
      m_testLaunch = detectTestLaunch();
      applyDisplayName();
      QTimer::singleShot(0, this, [this] { initialSweep(); });
      QTimer::singleShot(500, this, [this] { actionSweep(); });
      QTimer::singleShot(2000, this, [this] { actionSweep(); });
    }
  }

  bool eventFilter(QObject* watched, QEvent* event) override {
    if (!m_active || m_applying || watched == nullptr || event == nullptr) {
      return false;
    }
    const QEvent::Type type = event->type();
    switch (type) {
    case QEvent::Show:
    case QEvent::ShowToParent:
    case QEvent::Polish:
    case QEvent::WindowTitleChange:
    case QEvent::ModifiedChange:
    case QEvent::StyleChange:
    case QEvent::ActionAdded:
    case QEvent::ActionChanged:
      break;
    default:
      return false;
    }

    if (type == QEvent::ActionAdded || type == QEvent::ActionChanged) {
      QAction* action = static_cast<QActionEvent*>(event)->action();
      if (action != nullptr) {
        handleAction(action);
      }
    }

    processObject(watched, type);
    return false;
  }

private:
  static bool isMitcadExecutable() {
    const QString exeName = QFileInfo(QCoreApplication::applicationFilePath()).fileName();
    return exeName.compare(QLatin1String("mitcad.exe"), Qt::CaseInsensitive) == 0;
  }

  static bool detectTestLaunch() {
    const char* testEnvFlags[] = {
        "LITECAD_TEST", "LITECAD_UI_TEST", "LITECAD_AUTOTEST",
    };
    for (const char* key : testEnvFlags) {
      if (qgetenv(key) == "1") {
        return true;
      }
    }
    return false;
  }

  QString brandFullName() const { return QStringLiteral("LiteCAD-AI v") + m_version; }

  static bool isHiddenWidgetName(const QString& name) {
    static const QSet<QString> names = {
        QStringLiteral("boostButton"),
        QStringLiteral("discordButton"),
        QStringLiteral("versionWatermark"),
        QStringLiteral("boostVisible"),
        QStringLiteral("discordVisible"),
        QStringLiteral("showVersionInView"),
        QStringLiteral("startPageWhatsNew"),
        QStringLiteral("startCloudCard"),
    };
    return names.contains(name);
  }

  void applyDisplayName() {
    const QString desired = brandFullName();
    QScopedValueRollback<bool> guard(m_applying, true);
    if (QGuiApplication::applicationDisplayName() != desired) {
      QGuiApplication::setApplicationDisplayName(desired);
    }
    QApplication::setWindowIcon(litecad::brandIcon());
  }

  QString rebrandTitle(const QString& title) const {
    const QString oldTail = QStringLiteral("MitCad 0.97.0");
    const QString starSuffix = QStringLiteral("[*]");
    const QString newTail = brandFullName();

    if (title.endsWith(oldTail + starSuffix)) {
      const qsizetype pos = title.size() - starSuffix.size() - oldTail.size();
      return title.left(pos) + newTail + title.mid(pos + oldTail.size());
    }
    if (title.endsWith(oldTail)) {
      return title.left(title.size() - oldTail.size()) + newTail;
    }
    qsizetype end = title.size();
    while (end > 0 && title.at(end - 1).isSpace()) {
      --end;
    }
    if (end > 0 && title.left(end).endsWith(oldTail)) {
      const qsizetype pos = end - oldTail.size();
      return title.left(pos) + newTail + title.mid(end);
    }
    return title;
  }

  void applyWindowTitle(QWindow* win) {
    if (win == nullptr || !win->isTopLevel()) {
      return;
    }
    QScopedValueRollback<bool> guard(m_applying, true);
    win->setIcon(litecad::brandIcon());
    const QString branded = rebrandTitle(win->title());
    if (branded != win->title()) {
      win->setTitle(branded);
    }
  }

  void applyWindowTitle(QWidget* widget) {
    if (widget == nullptr ||
        (!widget->isWindow() && qobject_cast<QMainWindow*>(widget) == nullptr)) {
      return;
    }
    {
      QScopedValueRollback<bool> guard(m_applying, true);
      widget->setWindowIcon(litecad::brandIcon());
      const QString branded = rebrandTitle(widget->windowTitle());
      if (branded != widget->windowTitle()) {
        widget->setWindowTitle(branded);
      }
    }
    applyWindowTitle(widget->windowHandle());
  }

  static void setLabelText(QLabel* label, const QString& text) {
    if (label != nullptr && label->text() != text) {
      label->setText(text);
    }
  }

  void setWidgetToolTip(QWidget* widget, const QString& tip) {
    if (widget != nullptr && widget->toolTip() != tip) {
      QScopedValueRollback<bool> guard(m_applying, true);
      widget->setToolTip(tip);
    }
  }

  void handleAction(QAction* action) {
    if (action == nullptr || !m_active) {
      return;
    }
    QScopedValueRollback<bool> guard(m_applying, true);
    const QString name = action->objectName();

    if (name == QLatin1String("command_view.chat")) {
      const QString chatText = QStringLiteral("AI 对话");
      if (action->text() != chatText) {
        action->setText(chatText);
      }
      const QString tip = QStringLiteral("显示或隐藏 AI 对话侧栏，让 AI 助手协助创建和修改设计");
      if (action->toolTip() != tip) {
        action->setToolTip(tip);
      }
    }

    if (action->menuRole() == QAction::AboutRole || action->text() == QLatin1String("About MitCad") ||
        action->text() == QStringLiteral("关于 MitCad")) {
      const QString aboutText = QStringLiteral("关于 LiteCAD-AI");
      if (action->text() != aboutText) {
        action->setText(aboutText);
      }
    }

    const bool hideAction =
        name == QLatin1String("command_help.discord") || name == QLatin1String("help.discord") ||
        name == QLatin1String("command_help.check_updates");
    if (hideAction && action->isVisible()) {
      action->setVisible(false);
    }
  }

  void maybeBrandAboutBox(QMessageBox* box) {
    if (box == nullptr) {
      return;
    }
    const QString currentText = box->text();
    if (!currentText.contains(QStringLiteral("<h3>MitCad 0.97.0</h3>")) ||
        (!currentText.contains(QStringLiteral("3Dconnexion")) &&
         !currentText.contains(QStringLiteral("Open CASCADE")))) {
      return;
    }

    const QString h3Open = QStringLiteral("<h3>");
    const QString h3Close = QStringLiteral("</h3>");
    const QString newH3 = QStringLiteral("<h3>") + brandFullName().toHtmlEscaped() + h3Close;
    const QString firstPara =
        QStringLiteral("<p>基于 MitCad 修改 · LiteCAD-AI 版权所有 © 2026 XiaoLaoHus</p>");

    QString next = currentText;
    const qsizetype h3Start = next.indexOf(h3Open, 0, Qt::CaseInsensitive);
    qsizetype insertPos = -1;
    if (h3Start >= 0) {
      const qsizetype h3End = next.indexOf(h3Close, h3Start, Qt::CaseInsensitive);
      if (h3End > h3Start) {
        next.replace(h3Start, h3End + h3Close.size() - h3Start, newH3);
        insertPos = h3Start + newH3.size();
      }
    }
    if (!next.contains(QStringLiteral("基于 MitCad 修改"))) {
      if (insertPos >= 0) {
        next.insert(insertPos, firstPara);
      } else {
        next.prepend(firstPara);
      }
    }

    QScopedValueRollback<bool> guard(m_applying, true);
    const QString aboutTitle = QStringLiteral("关于 LiteCAD-AI");
    if (box->windowTitle() != aboutTitle) {
      box->setWindowTitle(aboutTitle);
    }
    if (next != box->text()) {
      box->setText(next);
    }
    box->setIconPixmap(litecad::brandIcon().pixmap(64, 64));
    box->setWindowIcon(litecad::brandIcon());
  }

  static QMainWindow* nearestMainWindow(QWidget* widget) {
    for (QWidget* p = widget; p != nullptr; p = p->parentWidget()) {
      if (auto* mw = qobject_cast<QMainWindow*>(p)) {
        return mw;
      }
    }
    return nullptr;
  }

  QAction* findChatAction(QWidget* context) {
    if (context == nullptr) {
      return nullptr;
    }
    QWidget* top = nearestMainWindow(context);
    if (top == nullptr) {
      top = context->window();
    }
    if (top == nullptr) {
      return nullptr;
    }
    const QList<QAction*> matches =
        top->findChildren<QAction*>(QStringLiteral("command_view.chat"));
    for (QAction* action : matches) {
      if (action != nullptr) {
        handleAction(action);
        return action;
      }
    }
    QList<QWidget*> widgets = top->findChildren<QWidget*>();
    widgets.prepend(top);
    for (QWidget* widget : widgets) {
      const QList<QAction*> actions = widget->actions();
      for (QAction* action : actions) {
        if (action != nullptr && action->objectName() == QLatin1String("command_view.chat")) {
          handleAction(action);
          return action;
        }
      }
    }
    return nullptr;
  }

  static QLayout* findHeaderLayout(QWidget* startPage, QWidget* anchor) {
    if (startPage == nullptr || anchor == nullptr) {
      return nullptr;
    }
    for (QWidget* parent = anchor->parentWidget(); parent != nullptr; parent = parent->parentWidget()) {
      QLayout* layout = parent->layout();
      if (layout != nullptr) {
        if (layout->indexOf(anchor) >= 0) {
          return layout;
        }
        for (int i = 0; i < layout->count(); ++i) {
          QLayoutItem* item = layout->itemAt(i);
          QLayout* sub = item != nullptr ? item->layout() : nullptr;
          if (sub != nullptr && sub->indexOf(anchor) >= 0) {
            return sub;
          }
        }
      }
      if (parent == startPage) {
        break;
      }
    }
    return nullptr;
  }

  static QTabBar* findDocumentTabs(QWidget* context) {
    QWidget* top = context != nullptr ? context->window() : nullptr;
    return top != nullptr ? top->findChild<QTabBar*>(QStringLiteral("documentTabs")) : nullptr;
  }

  static bool hasCurrentDesignTab(QTabBar* tabs) {
    return tabs != nullptr && tabs->isVisible() && tabs->currentIndex() >= 0 &&
           tabs->currentIndex() < tabs->count();
  }

  void ensureStartChatButton(QWidget* startPage) {
    if (startPage == nullptr) {
      return;
    }
    const bool hasTab = hasCurrentDesignTab(findDocumentTabs(startPage));
    if (QPointer<QPushButton>& cached = m_startButtons[startPage]; cached != nullptr) {
      if (QAction* chat = findChatAction(startPage); chat != nullptr && cached->icon().isNull() && !chat->icon().isNull()) {
        cached->setIcon(chat->icon());
      }
      cached->setVisible(hasTab);
      return;
    }

    QScopedValueRollback<bool> guard(m_applying, true);
    auto* button = new QPushButton(QStringLiteral("AI 对话"), startPage);
    button->setObjectName(QStringLiteral("litecadStartChatButton"));
    button->setToolTip(QStringLiteral("打开 AI 对话侧栏"));
    button->setCursor(Qt::PointingHandCursor);
    button->setMinimumHeight(32);
    button->setStyleSheet(QStringLiteral(
        "QPushButton { background-color: #1976d2; color: #ffffff; border: none; border-radius: 6px; padding: 6px 16px; }"
        "QPushButton:hover { background-color: #1565c0; }"));
    button->setVisible(hasTab);
    if (QAction* chat = findChatAction(startPage)) {
      if (!chat->icon().isNull()) {
        button->setIcon(chat->icon());
      }
    }
    QPointer<QWidget> pageGuard(startPage);
    connect(button, &QPushButton::clicked, this, [this, pageGuard] {
      if (!m_active || pageGuard == nullptr) {
        return;
      }
      QTabBar* tabs = findDocumentTabs(pageGuard.data());
      if (!hasCurrentDesignTab(tabs)) {
        return;
      }
      const int index = tabs->currentIndex();
      const QPoint pos = tabs->tabRect(index).center();
      const QPointF globalPos = tabs->mapToGlobal(pos);
      QMouseEvent press(QEvent::MouseButtonPress, pos, globalPos, Qt::LeftButton, Qt::LeftButton, Qt::NoModifier);
      QCoreApplication::sendEvent(tabs, &press);
      QMouseEvent release(QEvent::MouseButtonRelease, pos, globalPos, Qt::LeftButton, Qt::NoButton, Qt::NoModifier);
      QCoreApplication::sendEvent(tabs, &release);

      QTimer::singleShot(200, this, [this, pageGuard] {
        if (!m_active || pageGuard == nullptr || pageGuard->isVisible()) {
          return;
        }
        QAction* chat = findChatAction(pageGuard.data());
        if (chat == nullptr) {
          return;
        }
        QWidget* scope = nearestMainWindow(pageGuard.data());
        if (scope == nullptr) {
          scope = pageGuard->window();
        }
        QWidget* card = scope != nullptr ? scope->findChild<QWidget*>(QStringLiteral("chatCard")) : nullptr;
        QWidget* dock = scope != nullptr ? scope->findChild<QWidget*>(QStringLiteral("chatDock")) : nullptr;
        const bool chatShown = chat->isChecked() ||
            (card != nullptr && card->isVisible()) || (dock != nullptr && dock->isVisible());
        if (!chatShown) {
          handleAction(chat);
          chat->trigger();
        }
      });
    });

    QWidget* whatsNew = startPage->findChild<QWidget*>(QStringLiteral("startPageWhatsNew"));
    QLayout* header = findHeaderLayout(startPage, whatsNew);
    if (auto* box = qobject_cast<QBoxLayout*>(header)) {
      box->addWidget(button, 0, Qt::AlignVCenter);
    } else if (header != nullptr) {
      header->addWidget(button);
    } else if (startPage->layout() != nullptr) {
      startPage->layout()->addWidget(button);
    }

    m_startButtons.insert(startPage, button);
    connect(startPage, &QObject::destroyed, this, [this, key = startPage] { m_startButtons.remove(key); });
  }

  void autoOpenTick(QPointer<QWidget> win, QWidget* key, int attempt) {
    if (win == nullptr || !m_active || m_testLaunch || !m_autoOpenWindows.contains(key)) {
      return;
    }
    auto reschedule = [this, win, key, attempt](int delayMs) {
      QTimer::singleShot(delayMs, this, [this, win, key, attempt] {
        autoOpenTick(win, key, attempt + 1);
      });
    };

    if (!win->isVisible()) {
      if (attempt < 4) {
        reschedule(300);
      } else {
        m_autoOpenWindows.remove(key);
      }
      return;
    }
    if (QApplication::activeModalWidget() != nullptr) {
      if (attempt < 8) {
        reschedule(500);
      }
      return;
    }

    QAction* chat = findChatAction(win.data());
    if (chat == nullptr) {
      if (attempt < 4) {
        reschedule(300);
      } else {
        m_autoOpenWindows.remove(key);
      }
      return;
    }
    handleAction(chat);

    QWidget* card = win->findChild<QWidget*>(QStringLiteral("chatCard"));
    QWidget* dock = win->findChild<QWidget*>(QStringLiteral("chatDock"));
    const bool alreadyOpen = chat->isChecked() ||
        (card != nullptr && card->isVisible()) ||
        (dock != nullptr && dock->isVisible());
    if (alreadyOpen) {
      return;
    }
    chat->trigger();
  }

  void scheduleChatAutoOpen(QWidget* context) {
    if (m_testLaunch || context == nullptr) {
      return;
    }
    QWidget* panel = context->objectName() == QLatin1String("chatPanel")
                         ? context
                         : context->findChild<QWidget*>(QStringLiteral("chatPanel"));
    QMainWindow* owner = panel != nullptr ? nearestMainWindow(panel) : nullptr;
    if (owner == nullptr || m_autoOpenWindows.contains(owner)) {
      return;
    }
    QWidget* key = owner;
    m_autoOpenWindows.insert(key);
    connect(owner, &QObject::destroyed, this, [this, key] { m_autoOpenWindows.remove(key); });
    QPointer<QWidget> guard(owner);
    QTimer::singleShot(350, this, [this, guard, key] { autoOpenTick(guard, key, 0); });
  }

  void onMainWindowShown(QWidget* window) {
    if (window == nullptr || m_seenMainWindows.contains(window)) {
      return;
    }
    if (qobject_cast<QMainWindow*>(window) == nullptr ||
        (window->findChild<QWidget*>(QStringLiteral("titleVersion")) == nullptr &&
         window->findChild<QWidget*>(QStringLiteral("chatPanel")) == nullptr)) {
      return;
    }
    m_seenMainWindows.insert(window);
    connect(window, &QObject::destroyed, this, [this, key = window] {
      m_seenMainWindows.remove(key);
      m_autoOpenWindows.remove(key);
    });

    window->setWindowIcon(litecad::brandIcon());
    if (!m_readySignalled) {
      litecad::signalReady(m_version);
      m_readySignalled = true;
    }

    QAction* chat = findChatAction(window);
    qInfo().noquote() << QStringLiteral("LiteCAD-AI theme ready: version=%1, chat action available=%2")
                             .arg(m_version, chat != nullptr ? QStringLiteral("true") : QStringLiteral("false"));

    scheduleChatAutoOpen(window);
  }

  void handleWidget(QWidget* widget, QEvent::Type type) {
    if (widget == nullptr) {
      return;
    }
    const QString name = widget->objectName();

    if (!name.isEmpty() && isHiddenWidgetName(name)) {
      if (!widget->isHidden()) {
        {
          QScopedValueRollback<bool> guard(m_applying, true);
          widget->hide();
        }
        QPointer<QWidget> weak(widget);
        QTimer::singleShot(0, this, [weak] {
          if (weak != nullptr && !weak->isHidden()) {
            weak->hide();
          }
        });
      }
      return;
    }

    if (!name.isEmpty()) {
      if (name == QLatin1String("startPageTitle")) {
        if (QLabel* label = qobject_cast<QLabel*>(widget)) {
          QScopedValueRollback<bool> guard(m_applying, true);
          setLabelText(label, QStringLiteral("欢迎使用 LiteCAD-AI"));
        }
      } else if (name == QLatin1String("startPageSubtitle")) {
        if (QLabel* label = qobject_cast<QLabel*>(widget)) {
          QScopedValueRollback<bool> guard(m_applying, true);
          setLabelText(label, QStringLiteral("开启新设计，或继续上次的创作。"));
        }
      } else if (name == QLatin1String("titleVersion")) {
        if (QLabel* label = qobject_cast<QLabel*>(widget)) {
          QScopedValueRollback<bool> guard(m_applying, true);
          setLabelText(label, QStringLiteral("LiteCAD-AI  v") + m_version);
        }
        setWidgetToolTip(widget, QStringLiteral("当前运行的 LiteCAD-AI 版本"));
      } else if (name == QLatin1String("titleHelp")) {
        setWidgetToolTip(widget, QStringLiteral("帮助：用户指南、键盘快捷键与关于 LiteCAD-AI"));
      } else if (name == QLatin1String("startPage") &&
                 (type == QEvent::Polish || type == QEvent::Show)) {
        ensureStartChatButton(widget);
      } else if (name == QLatin1String("chatPanel") &&
                 (type == QEvent::Polish || type == QEvent::Show || type == QEvent::ShowToParent)) {
        scheduleChatAutoOpen(widget);
      }
    }

    switch (type) {
    case QEvent::WindowTitleChange:
    case QEvent::ModifiedChange:
    case QEvent::Show:
    case QEvent::ShowToParent:
    case QEvent::Polish:
    case QEvent::StyleChange:
      if (widget->isWindow()) {
        applyWindowTitle(widget);
      }
      break;
    default:
      break;
    }

    if (QMessageBox* box = qobject_cast<QMessageBox*>(widget)) {
      if (type == QEvent::Polish || type == QEvent::Show || type == QEvent::WindowTitleChange) {
        maybeBrandAboutBox(box);
      }
      return;
    }

    if (QMenu* menu = qobject_cast<QMenu*>(widget)) {
      if (type == QEvent::Show || type == QEvent::Polish) {
        const QList<QAction*> items = menu->actions();
        for (QAction* action : items) {
          handleAction(action);
        }
      }
    }

    if (type == QEvent::Show && qobject_cast<QMainWindow*>(widget) != nullptr) {
      onMainWindowShown(widget);
    }
  }

  void processObject(QObject* obj, QEvent::Type type) {
    if (obj == nullptr) {
      return;
    }
    if (obj->isWidgetType()) {
      handleWidget(static_cast<QWidget*>(obj), type);
      return;
    }
    if (QAction* action = qobject_cast<QAction*>(obj)) {
      if (type == QEvent::ActionAdded || type == QEvent::ActionChanged) {
        handleAction(action);
      }
      return;
    }
    if (QWindow* win = qobject_cast<QWindow*>(obj)) {
      if (type == QEvent::WindowTitleChange || type == QEvent::Show || type == QEvent::Polish) {
        applyWindowTitle(win);
      }
    }
  }

  void actionSweep() {
    if (!m_active || qApp == nullptr) {
      return;
    }
    const QList<QAction*> actions = qApp->findChildren<QAction*>();
    for (QAction* action : actions) {
      handleAction(action);
    }
  }

  void initialSweep() {
    if (!m_active) {
      return;
    }
    applyDisplayName();
    const QList<QWidget*> tops = QApplication::topLevelWidgets();
    for (QWidget* widget : tops) {
      processObject(widget, QEvent::Polish);
    }
    actionSweep();
  }

  bool m_active = false;
  bool m_testLaunch = false;
  bool m_applying = false;
  bool m_readySignalled = false;
  QString m_version;
  QSet<QWidget*> m_seenMainWindows;
  QSet<QWidget*> m_autoOpenWindows;
  QHash<QWidget*, QPointer<QPushButton>> m_startButtons;
};

static void ensureBrandController() {
  if (qApp == nullptr) {
    return;
  }
  if (qApp->findChild<LiteCadBrandController*>(QStringLiteral("litecadBrandController"),
                                               Qt::FindDirectChildrenOnly) != nullptr) {
    return;
  }
  auto* controller = new LiteCadBrandController(qApp);
  controller->setObjectName(QStringLiteral("litecadBrandController"));
  qApp->installEventFilter(controller);
}

class LiteCadStylePlugin : public QStylePlugin {
  Q_OBJECT
  Q_PLUGIN_METADATA(IID "org.qt-project.Qt.QStyleFactoryInterface" FILE "litecad.json")

public:
  QStyle* create(const QString& key) override {
    if (key.isEmpty() || key.compare(QLatin1String("LiteCAD"), Qt::CaseInsensitive) == 0) {
      ensureBrandController();
      return new QProxyStyle(QStyleFactory::create(QStringLiteral("Fusion")));
    }
    return nullptr;
  }
};

#include "LiteCadStyle.moc"
