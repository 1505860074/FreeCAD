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

#include "Clipboard.h"

#include <algorithm>
#include <set>

#include <App/DocumentObject.h>
#include <Gui/Selection/Selection.h>

namespace Gui
{

Clipboard& Clipboard::instance()
{
    static Clipboard clipboard;
    return clipboard;
}

void Clipboard::registerHandler(ClipboardHandler* handler)
{
    if (!handler) {
        return;
    }
    if (std::find(handlers.begin(), handlers.end(), handler) == handlers.end()) {
        handlers.push_back(handler);
    }
}

void Clipboard::unregisterHandler(ClipboardHandler* handler)
{
    handlers.erase(std::remove(handlers.begin(), handlers.end(), handler), handlers.end());
}

bool Clipboard::hasHandlerForSelection(const std::vector<App::DocumentObject*>& selection) const
{
    return std::any_of(handlers.rbegin(), handlers.rend(), [&selection](ClipboardHandler* handler) {
        return handler && handler->canHandleSelection(selection);
    });
}

QMimeData* Clipboard::copySelection(const std::vector<App::DocumentObject*>& selection) const
{
    for (auto it = handlers.rbegin(); it != handlers.rend(); ++it) {
        ClipboardHandler* handler = *it;
        if (!handler || !handler->canHandleSelection(selection)) {
            continue;
        }
        if (QMimeData* data = handler->copy(selection)) {
            return data;
        }
    }
    return nullptr;
}

bool Clipboard::cutSelection(const std::vector<App::DocumentObject*>& selection) const
{
    for (auto it = handlers.rbegin(); it != handlers.rend(); ++it) {
        ClipboardHandler* handler = *it;
        if (!handler || !handler->canHandleSelection(selection)) {
            continue;
        }
        if (handler->cut(selection)) {
            return true;
        }
    }
    return false;
}

bool Clipboard::canPaste(const QMimeData* mimeData) const
{
    return std::any_of(handlers.rbegin(), handlers.rend(), [mimeData](ClipboardHandler* handler) {
        return handler && handler->canPaste(mimeData);
    });
}

bool Clipboard::paste(const QMimeData* mimeData) const
{
    for (auto it = handlers.rbegin(); it != handlers.rend(); ++it) {
        ClipboardHandler* handler = *it;
        if (!handler || !handler->canPaste(mimeData)) {
            continue;
        }
        if (handler->paste(mimeData)) {
            return true;
        }
    }
    return false;
}

std::vector<App::DocumentObject*> getClipboardSelection()
{
    std::vector<App::DocumentObject*> selection;
    std::set<App::DocumentObject*> seen;
    for (const auto& item : Selection().getCompleteSelection()) {
        App::DocumentObject* obj = item.pObject;
        if (obj && obj->isAttachedToDocument() && seen.insert(obj).second) {
            selection.push_back(obj);
        }
    }
    return selection;
}

}  // namespace Gui
