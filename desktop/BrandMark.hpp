#pragma once
// SPDX-License-Identifier: MIT
// Copyright (C) 2026 XiaoLaoHus

#include <QByteArray>
#include <QColor>
#include <QFile>
#include <QFileDevice>
#include <QIcon>
#include <QIODevice>
#include <QPainter>
#include <QPixmap>
#include <QPointF>
#include <QPolygonF>
#include <QRectF>
#include <QString>
#include <QtGlobal>

namespace litecad {

inline QIcon brandIcon()
{
    QIcon icon;
    const int sizes[] = {16, 24, 32, 48, 64, 128, 256};
    const auto project = [](double x, double y, double z) {
        return QPointF(99.8715 + 0.96994845 * (x - y),
                       135.28 + 1.12 * (0.5 * (x + y) - z));
    };
    const QColor background(10, 42, 74);
    const QColor brightCyan(38, 226, 247);
    const QColor sideCyan(12, 158, 199);
    const QColor white(248, 253, 255);

    for (const int size : sizes) {
        QPixmap pixmap(size, size);
        pixmap.fill(Qt::transparent);
        QPainter painter(&pixmap);
        painter.setRenderHint(QPainter::Antialiasing, true);
        painter.scale(size / 256.0, size / 256.0);

        painter.setPen(Qt::NoPen);
        painter.setBrush(background);
        painter.drawRoundedRect(QRectF(10.0, 10.0, 236.0, 236.0), 48.0, 48.0);

        painter.setBrush(brightCyan);
        painter.drawPolygon(QPolygonF{
            project(0, 0, 92), project(34, 0, 92), project(34, 0, 32), project(108, 0, 32),
            project(108, 0, 0), project(108, 50, 0), project(0, 50, 0), project(0, 50, 92)});

        const auto face = [&painter](const QPolygonF& points, const QColor& color) {
            painter.setBrush(color);
            painter.drawPolygon(points);
        };
        face(QPolygonF{project(34, 0, 92), project(34, 50, 92), project(34, 50, 32), project(34, 0, 32)}, sideCyan);
        face(QPolygonF{project(108, 0, 0), project(108, 0, 32), project(108, 50, 32), project(108, 50, 0)}, sideCyan);
        face(QPolygonF{project(0, 0, 92), project(34, 0, 92), project(34, 50, 92), project(0, 50, 92)}, white);
        face(QPolygonF{project(34, 0, 32), project(108, 0, 32), project(108, 50, 32), project(34, 50, 32)}, white);
        face(QPolygonF{project(0, 50, 0), project(108, 50, 0), project(108, 50, 32),
                       project(34, 50, 32), project(34, 50, 92), project(0, 50, 92)}, brightCyan);

        painter.end();
        icon.addPixmap(pixmap);
    }
    return icon;
}

inline bool signalReady(const QString& version)
{
    const QString path = qEnvironmentVariable("LITECAD_READY_FILE");
    if (path.isEmpty())
        return false;

    QFile file(path);
    if (!file.open(QIODevice::NewOnly | QIODevice::WriteOnly))
        return false;

    const QByteArray utf8 = version.toUtf8();
    bool ok = file.write(utf8) == utf8.size();
    if (ok)
        ok = file.flush();
    file.close();
    return ok && file.error() == QFileDevice::NoError;
}

}
