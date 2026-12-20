using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

class UnpackVmtoc
{
    const int MaxDecodedBytes = 512 * 1024 * 1024; // 512 MiB sanity ceiling

    static uint ReadU32BE(byte[] buf, int off)
    {
        return ((uint)buf[off] << 24) | ((uint)buf[off + 1] << 16) | ((uint)buf[off + 2] << 8) | buf[off + 3];
    }

    static string ResolveSafePath(string rootFull, string rel)
    {
        if (string.IsNullOrWhiteSpace(rel))
            throw new InvalidDataException("Empty relative path in TOC");
        if (Path.IsPathRooted(rel) || rel.Contains(":") || rel.StartsWith("\\") || rel.StartsWith("/"))
            throw new InvalidDataException("Absolute or drive-qualified path rejected: " + rel);
        string[] parts = rel.Split(new[] { '\\', '/' }, StringSplitOptions.None);
        foreach (string p in parts)
        {
            if (p == ".." || p == "." || p.Length == 0)
                throw new InvalidDataException("Unsafe path segment in TOC: " + rel);
        }
        string combined = Path.GetFullPath(Path.Combine(rootFull, rel));
        string rootPrefix = rootFull.EndsWith(Path.DirectorySeparatorChar.ToString())
            ? rootFull
            : rootFull + Path.DirectorySeparatorChar;
        if (!combined.StartsWith(rootPrefix, StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Path escapes root directory: " + rel);
        return combined;
    }

    struct RangeDecoder
    {
        byte[] d;
        int p;
        int[] freq;
        int[] cum;
        uint total;
        byte[] lut;
        uint low;
        uint range;
        uint code;

        public RangeDecoder(byte[] data)
        {
            if (data.Length < 260)
                throw new InvalidDataException("Range-coded stream shorter than 260-byte header");
            d = data;
            freq = new int[256];
            cum = new int[257];
            for (int i = 0; i < 256; i++)
            {
                freq[i] = data[i];
                cum[i + 1] = cum[i] + freq[i];
            }
            p = 256;
            total = (uint)(cum[256] & 0xFFFF);
            if (total == 0 || total > 8204)
                throw new InvalidDataException("Invalid range-coder LUT total: " + total);
            lut = new byte[total];
            int v7 = 0;
            for (int sym = 0; sym < 256; sym++)
            {
                int end = cum[sym + 1];
                while (v7 < end)
                    lut[v7++] = (byte)sym;
            }
            low = 0;
            range = 0xFFFFFFFFu;
            code = 0;
            for (int i = 0; i < 4; i++)
            {
                int b = NextByte();
                if (b < 0) throw new InvalidDataException("Truncated range-coder initial code");
                code = (code << 8) | (uint)b;
            }
        }

        int NextByte()
        {
            if (p >= d.Length) return -1;
            return d[p++];
        }

        public int Get()
        {
            while (((low + range) ^ low) < 0x1000000u)
            {
                int b = NextByte();
                if (b < 0) return -1;
                low <<= 8;
                range <<= 8;
                code = (code << 8) | (uint)b;
            }
            while (range < 0x2000u)
            {
                int b = NextByte();
                if (b < 0) return -1;
                uint old = low;
                low = old << 8;
                range = (uint)(-(int)(old << 8)) & 0x1FFF00u;
                code = (code << 8) | (uint)b;
            }
            uint r = range / total;
            if (r == 0) return -1;
            uint idx = (code - low) / r;
            if (idx >= total) return -1;
            byte sym = lut[idx];
            low += (uint)cum[sym] * r;
            range = (uint)freq[sym] * r;
            return sym;
        }
    }

    internal static byte[] Unpack(byte[] data, int outSize, byte flag)
    {
        if (flag > 3)
            throw new InvalidDataException("Unsupported codec flag: " + flag);
        if (flag == 0)
        {
            if (data.Length != outSize)
                throw new InvalidDataException(string.Format("Stored size mismatch: expected={0}, got={1}", outSize, data.Length));
            return data;
        }
        bool useRange = (flag & 2) != 0;
        bool useLzss = (flag & 1) != 0;
        RangeDecoder rd = useRange ? new RangeDecoder(data) : default(RangeDecoder);
        int rawPos = 0;

        byte[] output = new byte[outSize];
        int outPos = 0;

        if (!useLzss)
        {
            while (outPos < outSize)
            {
                int v = useRange ? rd.Get() : (rawPos < data.Length ? data[rawPos++] : -1);
                if (v < 0) break;
                output[outPos++] = (byte)v;
            }
            if (outPos != outSize)
                throw new InvalidDataException(string.Format("Truncated range decode: expected={0}, got={1}", outSize, outPos));
            return output;
        }

        byte[] ring = new byte[4096];
        int pos = 4078;
        int state = 0;
        int flagbyte = 0;
        int mask = 0;
        int matchlo = 0;

        while (outPos < outSize)
        {
            int v = useRange ? rd.Get() : (rawPos < data.Length ? data[rawPos++] : -1);
            if (v < 0) break;
            if (state == 0)
            {
                flagbyte = v;
                mask = 1;
                state = (v & 1) == 0 ? 2 : 1;
                continue;
            }
            if (state == 1)
            {
                byte bv = (byte)v;
                output[outPos++] = bv;
                ring[pos] = bv;
                pos = (pos + 1) & 0xFFF;
            }
            else if (state == 2)
            {
                matchlo = v;
                state = 3;
                continue;
            }
            else
            {
                int n = (v & 0xF) + 3;
                int off = (((v << 4) & 0xF00) | matchlo) & 0xFFF;
                for (int k = 0; k < n && outPos < outSize; k++)
                {
                    byte c = ring[off];
                    off = (off + 1) & 0xFFF;
                    output[outPos++] = c;
                    ring[pos] = c;
                    pos = (pos + 1) & 0xFFF;
                }
            }
            mask = (mask << 1) & 0xFF;
            if (mask == 0)
                state = 0;
            else
                state = (flagbyte & mask) == 0 ? 2 : 1;
        }
        if (outPos != outSize)
            throw new InvalidDataException(string.Format("Truncated LZSS decode: expected={0}, got={1}", outSize, outPos));
        return output;
    }

    static int Main(string[] args)
    {
        if (args.Length < 3)
        {
            Console.WriteLine("Usage: unpack_vmtoc.exe <game_dir> <out_dir> <ext_or_name1> [ext_or_name2 ...]");
            return 1;
        }
        string gameDir = Path.GetFullPath(args[0]);
        string outDir = Path.GetFullPath(args[1]);
        string[] filters = args.Skip(2).Select(s => s.ToLowerInvariant().Replace('/', '\\')).ToArray();

        string tocPath = Path.Combine(gameDir, "index.vmtoc");
        if (!File.Exists(tocPath))
        {
            Console.Error.WriteLine("MISSING TOC: " + tocPath);
            return 1;
        }
        byte[] tocBytes = File.ReadAllBytes(tocPath);
        if (tocBytes.Length == 0 || (tocBytes.Length % 48) != 0)
        {
            Console.Error.WriteLine("INVALID TOC SIZE (must be non-empty multiple of 48 B): " + tocBytes.Length);
            return 1;
        }

        var jobs = new List<Tuple<string, string, string, int, byte>>();
        var seenPaths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        int count = tocBytes.Length / 48;
        for (int i = 0; i < count; i++)
        {
            int off = i * 48;
            int nul = Array.IndexOf(tocBytes, (byte)0, off, 32);
            int nameLen = nul < 0 ? 32 : (nul - off);
            string rel = Encoding.ASCII.GetString(tocBytes, off, nameLen).ToLowerInvariant();
            if (string.IsNullOrEmpty(rel))
            {
                Console.Error.WriteLine("INVALID EMPTY TOC RECORD AT INDEX " + i);
                return 1;
            }
            uint uSize = ReadU32BE(tocBytes, off + 32);
            byte flag = tocBytes[off + 36];
            if (flag > 3 || uSize > (uint)MaxDecodedBytes)
            {
                Console.Error.WriteLine("INVALID TOC METADATA AT {0}: size={1}, flag={2}", rel, uSize, flag);
                return 1;
            }
            string srcPath, dstPath;
            try
            {
                srcPath = ResolveSafePath(gameDir, rel);
                dstPath = ResolveSafePath(outDir, rel);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("PATH REJECTED: " + ex.Message);
                return 1;
            }
            if (!seenPaths.Add(dstPath))
            {
                Console.Error.WriteLine("DUPLICATE NORMALIZED PATH IN TOC: " + rel);
                return 1;
            }
            bool match = filters.Any(f => f == "*" || rel.EndsWith(f) || rel == f);
            if (!match) continue;
            jobs.Add(Tuple.Create(rel, srcPath, dstPath, (int)uSize, flag));
        }

        Console.WriteLine("Validated {0} TOC records; matched {1} entries.", count, jobs.Count);
        int ok = 0, bad = 0;
        var sw = System.Diagnostics.Stopwatch.StartNew();

        Parallel.ForEach(jobs, new ParallelOptions { MaxDegreeOfParallelism = 2 }, job =>
        {
            string rel = job.Item1;
            string srcPath = job.Item2;
            string dstPath = job.Item3;
            int decSize = job.Item4;
            byte flag = job.Item5;
            if (!File.Exists(srcPath))
            {
                Console.Error.WriteLine("MISSING: " + srcPath);
                Interlocked.Increment(ref bad);
                return;
            }
            try
            {
                byte[] raw = File.ReadAllBytes(srcPath);
                byte[] dec = Unpack(raw, decSize, flag);
                if (dec.Length != decSize)
                    throw new InvalidDataException(string.Format("Size mismatch expected={0} got={1}", decSize, dec.Length));

                string dir = Path.GetDirectoryName(dstPath);
                if (!string.IsNullOrEmpty(dir)) Directory.CreateDirectory(dir);
                string tmpPath = dstPath + ".tmp." + Thread.CurrentThread.ManagedThreadId;
                File.WriteAllBytes(tmpPath, dec);
                if (File.Exists(dstPath)) File.Delete(dstPath);
                File.Move(tmpPath, dstPath);
                Interlocked.Increment(ref ok);
            }
            catch (Exception ex)
            {
                Console.Error.WriteLine("FAILED {0}: {1}", rel, ex.Message);
                Interlocked.Increment(ref bad);
            }
        });

        sw.Stop();
        Console.WriteLine("Done in {0:F2}s: {1}/{2} verified & published atomically, {3} errors.", sw.Elapsed.TotalSeconds, ok, jobs.Count, bad);
        return bad == 0 ? 0 : 2;
    }
}
