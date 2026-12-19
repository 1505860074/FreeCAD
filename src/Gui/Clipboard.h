// SPDX-License-Identifier: LGPL-2.1-or-later

/***************************************************************************
 *   This file is part of the FreeCAD CAx development system.
 *
 *   This library is free software; you can redistribute it and/or
 *   modify it under the terms of the GNU Library General Public
 *   License as published by the Free Software Foundation; either
 *   version 2 of the License, or (at your option) any later version.
 *
 *   This library is distributed in the hope that it will be useful,
 *   but WITHOUT ANY WARRANTY; without even the implied warranty of
 *   MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
 *   GNU Library General Public License for more details.
 *
 *   You should have received a copy of the GNU Library General Public
 *   License along with this library; see the file COPYING.LIB. If not,
 *   write to the Free Software Foundation, Inc., 59 Temple Place,
 *   Suite 330, Boston, MA  02111-1307, USA.
 *
 ***************************************************************************/

#pragma once

#include <vector>

#include <FCGlobal.h>

class QMimeData;

namespace App
{
class DocumentObject;
}

namespace Gui
{

/**
 * Extension point for module specific clipboard formats.
 *
 * Handlers are queried in reverse registration order. Returning @c true from
 * @c paste() means that the handler consumed the MIME data even if the paste
 * could not be applied (for example because no valid target is selected).
 */
class GuiExport ClipboardHandler
{
public:
    virtual ~ClipboardHandler() = default;

    virtual bool canHandleSelection(const std::vector<App::DocumentObject*>& selection) const = 0;
    virtual QMimeData* copy(const std::vector<App::DocumentObject*>& selection) const = 0;
    virtual bool cut(const std::vector<App::DocumentObject*>& selection) const = 0;
    virtual bool canPaste(const QMimeData* mimeData) const = 0;
    virtual bool paste(const QMimeData* mimeData) const = 0;
};

class GuiExport Clipboard
{
public:
    static Clipboard& instance();

    void registerHandler(ClipboardHandler* handler);
    void unregisterHandler(ClipboardHandler* handler);

    bool hasHandlerForSelection(const std::vector<App::DocumentObject*>& selection) const;
    QMimeData* copySelection(const std::vector<App::DocumentObject*>& selection) const;
    bool cutSelection(const std::vector<App::DocumentObject*>& selection) const;
    bool canPaste(const QMimeData* mimeData) const;
    bool paste(const QMimeData* mimeData) const;

private:
    Clipboard() = default;

    std::vector<ClipboardHandler*> handlers;
};

GuiExport std::vector<App::DocumentObject*> getClipboardSelection();

}  // namespace Gui
