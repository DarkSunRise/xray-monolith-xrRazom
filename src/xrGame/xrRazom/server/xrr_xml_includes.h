#pragma once

#include "xrr_headless.h"

namespace xrr_simulation
{
// One expansion of one gameplay XML can read the same sections thousands of
// times. Keep the bytes after recursive expansion, before DXML or TinyXML.
// The cache dies before callbacks run. UI resolution and wildcard enumeration
// keep their original code, and no data crosses a document or reload boundary.
class XmlIncludes
{
    xr_map<xr_string, xr_string> expanded;
    unsigned hits = 0;

public:
    template <class Parser>
    static void load(LPCSTR path, CMemoryWriter& out, IReader* reader, CXml* doc, LPCSTR name, Parser parse)
    {
        if (!no_device() || strncmp(name, "gameplay\\", 9) || xrr_server_has_flag("-s3_repeat_xml"))
        {
            parse(path, out, reader, doc, nullptr);
            return;
        }

        XmlIncludes cache;
        parse(path, out, reader, doc, &cache);
        if (!cache.hits) return;
        if (xrr_server_has_flag("-s3_verify_xml"))
        {
            CMemoryWriter reference;
            reader->seek(0);
            parse(path, reference, reader, doc, nullptr);
            R_ASSERT2(reference.size() == out.size() &&
                (!out.size() || memcmp(reference.pointer(), out.pointer(), out.size()) == 0), name);
        }
        if (xrr_server_has_flag("-s3_profile"))
            Msg("[s3headless] XML includes reused=%u bytes=%u verified=%u",
                cache.hits, out.size(), unsigned(xrr_server_has_flag("-s3_verify_xml")));
    }

    template <class Read>
    static void append(XmlIncludes* cache, LPCSTR name, CMemoryWriter& out, Read read)
    {
        if (!cache || strncmp(name, "gameplay\\", 9))
        {
            read();
            return;
        }
        const auto found = cache->expanded.find(name);
        if (found != cache->expanded.end())
        {
            const auto& text = found->second;
            if (!text.empty()) out.w(text.data(), u32(text.size()));
            ++cache->hits;
            return;
        }
        const auto start = out.tell();
        read();
        const auto count = out.tell() - start;
        if (count)
            cache->expanded.emplace(name, xr_string(reinterpret_cast<const char*>(out.pointer() + start), count));
    }
};
}
