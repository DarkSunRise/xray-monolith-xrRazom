#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
// Scripts ask for atlas sizes even without rendering. Traverse siblings
// once. Indexed reads restart at the first texture for every attribute.
inline bool load_icons(CUIXml& xml, xr_map<shared_str, TEX_INFO>& icons)
{
    if (!skip_ui_draw()) return false;
    for (auto* file = xml.NavigateToNode("file", 0); file; file = file->NextSibling("file"))
    {
        const shared_str name = xml.ReadAttrib(file, "name", "");
        for (auto* texture = file->FirstChild("texture"); texture; texture = texture->NextSibling("texture"))
        {
            const shared_str id = xml.ReadAttrib(texture, "id", "");
            auto& info = icons[id]; // The last definition wins.
            info.file = name;
            info.rect.x1 = xml.ReadAttribFlt(texture, "x");
            info.rect.x2 = xml.ReadAttribFlt(texture, "width") + info.rect.x1;
            info.rect.y1 = xml.ReadAttribFlt(texture, "y");
            info.rect.y2 = xml.ReadAttribFlt(texture, "height") + info.rect.y1;
            info.border_l = s16(xml.ReadAttribInt(texture, "border_l", 0));
            info.border_t = s16(xml.ReadAttribInt(texture, "border_t", 0));
            info.border_r = s16(xml.ReadAttribInt(texture, "border_r", 0));
            info.border_b = s16(xml.ReadAttribInt(texture, "border_b", 0));
        }
    }
    return true;
}
}
