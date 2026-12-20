// Standalone Windows PS3 Patcher for Trusty Bell: Chopin no Yume Reprise (JP BLJS10023)
// Zero-dependency .NET Framework 4.5+ (compile with csc.exe /r:System.IO.Compression.dll /r:System.IO.Compression.FileSystem.dll)
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;

class ApplyPS3Patch
{
    static readonly string[] TargetArchives = new[] { "btldata.files", "campdata.files", "cfdata.files", "evdata.files", "root.files" };

    static int Main(string[] args)
    {
        Console.OutputEncoding = Encoding.UTF8;
        Console.WriteLine("=====================================================================");
        Console.WriteLine("  《信赖铃音 ～肖邦之梦～ 再奏》(PS3 日版 BLJS10023) 汉化补丁安装器 v1.0");
        Console.WriteLine("=====================================================================");
        Console.WriteLine("说明：本工具全程只读原版游戏目录，绝不修改原版文件；将在新目录输出汉化结果。");
        Console.WriteLine();

        string baseDir = AppDomain.CurrentDomain.BaseDirectory;
        string deltaZip = Path.Combine(baseDir, "ps3_delta.zip");
        string scetoolRoot = Path.Combine(baseDir, "tools", "scetool");
        string scetoolExe = Path.Combine(scetoolRoot, "tool", "scetool.exe");

        if (!File.Exists(deltaZip)) { Fail("缺少补丁数据包: " + deltaZip); return 1; }
        if (!File.Exists(scetoolExe)) { Fail("缺少签名工具: " + scetoolExe); return 1; }

        string srcGameDir = null;
        string dstDir = null;
        bool overlayOnly = false;
        bool interactive = (args.Length < 2);

        if (args.Length >= 2)
        {
            srcGameDir = args[0].Trim('"', ' ');
            dstDir = args[1].Trim('"', ' ');
            for (int i = 2; i < args.Length; i++)
                if (args[i].Equals("--overlay", StringComparison.OrdinalIgnoreCase)) overlayOnly = true;
        }
        else
        {
            Console.Write("请输入干净日版 PS3 游戏根目录（包含 PS3_GAME 文件夹）:\n> ");
            srcGameDir = (Console.ReadLine() ?? "").Trim('"', ' ');
            Console.Write("请输入输出目录（必须为不存在的新目录，切勿填原版目录）:\n> ");
            dstDir = (Console.ReadLine() ?? "").Trim('"', ' ');
            Console.Write("输出模式 [1=仅输出6个汉化覆盖文件(推荐/省空间), 2=输出完整可玩PS3目录] (默认1): ");
            string m = (Console.ReadLine() ?? "").Trim();
            overlayOnly = (m != "2");
        }

        try
        {
            RunPatch(srcGameDir, dstDir, overlayOnly, deltaZip, scetoolRoot, scetoolExe);
            Console.WriteLine();
            Console.WriteLine("=====================================================================");
            Console.WriteLine("  [PASS] PS3 汉化补丁生成并校验通过！");
            Console.WriteLine("  输出位置: " + Path.GetFullPath(dstDir));
            if (overlayOnly)
                Console.WriteLine("  用法：将输出目录内的 PS3_GAME 文件夹覆盖到你的 PS3/RPCS3 游戏拷贝目录即可。");
            else
                Console.WriteLine("  用法：直接将输出目录加载到 RPCS3 或复制到 PS3 硬盘/外置盘运行。");
            Console.WriteLine("=====================================================================");
            if (interactive) { Console.WriteLine("按回车键退出..."); Console.ReadLine(); }
            return 0;
        }
        catch (Exception ex)
        {
            Fail(ex.Message);
            if (interactive) { Console.WriteLine("按回车键退出..."); Console.ReadLine(); }
            return 1;
        }
    }

    static void Fail(string msg)
    {
        Console.ForegroundColor = ConsoleColor.Red;
        Console.WriteLine("[ERROR] " + msg);
        Console.ResetColor();
    }

    static string ExtractJsonString(string json, string key)
    {
        var m = Regex.Match(json, "\"" + Regex.Escape(key) + "\"\\s*:\\s*\"([^\"]+)\"");
        if (!m.Success) throw new Exception("manifest.json 缺少字段: " + key);
        return m.Groups[1].Value;
    }

    static long ExtractJsonLong(string json, string key)
    {
        var m = Regex.Match(json, "\"" + Regex.Escape(key) + "\"\\s*:\\s*([0-9]+)");
        if (!m.Success) throw new Exception("manifest.json 缺少数值字段: " + key);
        return long.Parse(m.Groups[1].Value);
    }

    static string Sha256File(string path)
    {
        using (var sha = SHA256.Create())
        using (var fs = File.OpenRead(path))
            return BytesToHex(sha.ComputeHash(fs));
    }

    static string Sha256Head(string path, int count)
    {
        byte[] buf = new byte[count];
        using (var fs = File.OpenRead(path))
        {
            int read = 0;
            while (read < count)
            {
                int n = fs.Read(buf, read, count - read);
                if (n <= 0) break;
                read += n;
            }
            if (read != count) throw new Exception("文件头读取不足: " + path);
        }
        using (var sha = SHA256.Create())
            return BytesToHex(sha.ComputeHash(buf));
    }

    static string Sha256Range(FileStream fs, long offset, int length)
    {
        fs.Seek(offset, SeekOrigin.Begin);
        byte[] buf = new byte[length];
        int read = 0;
        while (read < length)
        {
            int n = fs.Read(buf, read, length - read);
            if (n <= 0) throw new Exception("读回校验提前 EOF");
            read += n;
        }
        using (var sha = SHA256.Create())
            return BytesToHex(sha.ComputeHash(buf));
    }

    static string BytesToHex(byte[] b)
    {
        var sb = new StringBuilder(b.Length * 2);
        for (int i = 0; i < b.Length; i++) sb.Append(b[i].ToString("x2"));
        return sb.ToString();
    }

    static uint ReadBE32(BinaryReader br)
    {
        byte[] b = br.ReadBytes(4);
        if (b.Length != 4) throw new EndOfStreamException();
        return ((uint)b[0] << 24) | ((uint)b[1] << 16) | ((uint)b[2] << 8) | b[3];
    }

    static ulong ReadBE64(BinaryReader br)
    {
        ulong hi = ReadBE32(br);
        ulong lo = ReadBE32(br);
        return (hi << 32) | lo;
    }

    static void ApplySparseDeltaToFile(string targetPath, Stream deltaStream)
    {
        using (var br = new BinaryReader(deltaStream))
        using (var fs = new FileStream(targetPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
        {
            uint count = ReadBE32(br);
            for (uint i = 0; i < count; i++)
            {
                ulong off = ReadBE64(br);
                uint len = ReadBE32(br);
                byte[] payload = br.ReadBytes((int)len);
                if (payload.Length != (int)len) throw new EndOfStreamException("Delta 截断");
                if ((long)off + len > fs.Length) throw new Exception("Delta 偏移越界: " + off);
                fs.Seek((long)off, SeekOrigin.Begin);
                fs.Write(payload, 0, (int)len);
            }
        }
    }

    static void RunSceTool(string scetoolRoot, string scetoolExe, string arguments)
    {
        var psi = new ProcessStartInfo
        {
            FileName = scetoolExe,
            Arguments = arguments,
            WorkingDirectory = scetoolRoot,
            UseShellExecute = false,
            RedirectStandardOutput = true,
            RedirectStandardError = true,
            CreateNoWindow = true
        };
        using (var p = Process.Start(psi))
        {
            string so = p.StandardOutput.ReadToEnd();
            string se = p.StandardError.ReadToEnd();
            p.WaitForExit();
            if (p.ExitCode != 0)
                throw new Exception("scetool 执行失败 (rc=" + p.ExitCode + "): " + so + " " + se);
        }
    }

    static void CopyDirRecursive(string src, string dst, HashSet<string> skipRelLower)
    {
        Directory.CreateDirectory(dst);
        foreach (string file in Directory.GetFiles(src))
        {
            string name = Path.GetFileName(file);
            if (skipRelLower != null && skipRelLower.Contains(name.ToLowerInvariant())) continue;
            File.Copy(file, Path.Combine(dst, name), false);
        }
        foreach (string sub in Directory.GetDirectories(src))
        {
            string name = Path.GetFileName(sub);
            CopyDirRecursive(sub, Path.Combine(dst, name), null);
        }
    }

    static void RunPatch(string srcGameDir, string dstDir, bool overlayOnly, string deltaZip, string scetoolRoot, string scetoolExe)
    {
        if (string.IsNullOrWhiteSpace(srcGameDir) || !Directory.Exists(srcGameDir))
            throw new Exception("原版游戏目录不存在: " + srcGameDir);
        if (string.IsNullOrWhiteSpace(dstDir))
            throw new Exception("输出目录不能为空");

        string fullSrc = Path.GetFullPath(srcGameDir).TrimEnd('\\', '/');
        string fullDst = Path.GetFullPath(dstDir).TrimEnd('\\', '/');
        if (string.Equals(fullSrc, fullDst, StringComparison.OrdinalIgnoreCase))
            throw new Exception("安全拦截：输出目录不能与原版游戏目录相同！");
        if (Directory.Exists(fullDst) && (Directory.GetFiles(fullDst).Length > 0 || Directory.GetDirectories(fullDst).Length > 0))
            throw new Exception("安全拦截：输出目录已存在且非空，请指定新的空目录: " + fullDst);

        string srcUsr = Path.Combine(fullSrc, "PS3_GAME", "USRDIR");
        string srcEboot = Path.Combine(srcUsr, "EBOOT.BIN");
        string srcArcDir = Path.Combine(srcUsr, "archives");
        if (!File.Exists(srcEboot) || !Directory.Exists(srcArcDir))
            throw new Exception("未找到 PS3_GAME\\USRDIR\\EBOOT.BIN 或 archives 目录，请确认选择了正确的 PS3 游戏根目录。");

        using (var zip = ZipFile.OpenRead(deltaZip))
        {
            var manEntry = zip.GetEntry("manifest.json");
            if (manEntry == null) throw new Exception("ps3_delta.zip 缺少 manifest.json");
            string manJson;
            using (var sr = new StreamReader(manEntry.Open(), Encoding.UTF8))
                manJson = sr.ReadToEnd();

            string expRetailBinSha = ExtractJsonString(manJson, "retail_bin_sha256");
            string expRetailElfSha = ExtractJsonString(manJson, "retail_elf_sha256");
            string expPatchedElfSha = ExtractJsonString(manJson, "patched_elf_sha256");

            Console.WriteLine("[1/4] 校验原版日版 BLJS10023 源文件...");
            string actBinSha = Sha256File(srcEboot);
            if (!string.Equals(actBinSha, expRetailBinSha, StringComparison.OrdinalIgnoreCase))
                throw new Exception("EBOOT.BIN 校验不匹配！需要纯净日版 BLJS10023 原版 EBOOT.BIN。实测 SHA-256=" + actBinSha);

            foreach (string arc in TargetArchives)
            {
                string ap = Path.Combine(srcArcDir, arc);
                if (!File.Exists(ap)) throw new Exception("缺少原版封包: " + ap);
                var mArc = Regex.Match(manJson, "\"" + Regex.Escape(arc) + "\"\\s*:\\s*\\{([^\\}]+)\\}");
                if (!mArc.Success) throw new Exception("manifest.json 缺少封包记录: " + arc);
                long expSz = ExtractJsonLong(mArc.Groups[1].Value, "size");
                string expHdr = ExtractJsonString(mArc.Groups[1].Value, "header_64k_sha256");
                if (new FileInfo(ap).Length != expSz)
                    throw new Exception(arc + " 文件大小不匹配，预期 " + expSz);
                if (!string.Equals(Sha256Head(ap, 65536), expHdr, StringComparison.OrdinalIgnoreCase))
                    throw new Exception(arc + " 文件头校验不匹配，请使用纯净原版文件！");
            }
            Console.WriteLine("  原版 EBOOT.BIN 及 5 个目标封包校验全部通过。");

            string dstUsr = Path.Combine(fullDst, "PS3_GAME", "USRDIR");
            string dstArcDir = Path.Combine(dstUsr, "archives");
            Directory.CreateDirectory(dstArcDir);

            if (!overlayOnly)
            {
                Console.WriteLine("[附加] 正在复制原版其余文件构建完整可玩目录（耗时视磁盘速度而定）...");
                if (File.Exists(Path.Combine(fullSrc, "PS3_DISC.SFB")))
                    File.Copy(Path.Combine(fullSrc, "PS3_DISC.SFB"), Path.Combine(fullDst, "PS3_DISC.SFB"), false);
                string srcPs3Game = Path.Combine(fullSrc, "PS3_GAME");
                string dstPs3Game = Path.Combine(fullDst, "PS3_GAME");
                foreach (string f in Directory.GetFiles(srcPs3Game))
                    File.Copy(f, Path.Combine(dstPs3Game, Path.GetFileName(f)), false);
                foreach (string d in Directory.GetDirectories(srcPs3Game))
                {
                    string dn = Path.GetFileName(d);
                    if (dn.Equals("USRDIR", StringComparison.OrdinalIgnoreCase)) continue;
                    CopyDirRecursive(d, Path.Combine(dstPs3Game, dn), null);
                }
                foreach (string f in Directory.GetFiles(srcUsr))
                {
                    string fn = Path.GetFileName(f);
                    if (fn.Equals("EBOOT.BIN", StringComparison.OrdinalIgnoreCase)) continue;
                    File.Copy(f, Path.Combine(dstUsr, fn), false);
                }
                foreach (string d in Directory.GetDirectories(srcUsr))
                {
                    string dn = Path.GetFileName(d);
                    if (dn.Equals("archives", StringComparison.OrdinalIgnoreCase)) continue;
                    CopyDirRecursive(d, Path.Combine(dstUsr, dn), null);
                }
                var skipSet = new HashSet<string>(TargetArchives, StringComparer.OrdinalIgnoreCase);
                foreach (string f in Directory.GetFiles(srcArcDir))
                {
                    string fn = Path.GetFileName(f);
                    if (skipSet.Contains(fn)) continue;
                    Console.WriteLine("  复制未修改封包: " + fn);
                    File.Copy(f, Path.Combine(dstArcDir, fn), false);
                }
            }

            Console.WriteLine("[2/4] 解密、修补并重签 EBOOT.BIN...");
            string tmpDir = Path.Combine(Path.GetTempPath(), "tb_ps3_patch_" + Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(tmpDir);
            try
            {
                string tmpElf = Path.Combine(tmpDir, "EBOOT.elf");
                string tmpRtElf = Path.Combine(tmpDir, "EBOOT_rt.elf");
                string dstEboot = Path.Combine(dstUsr, "EBOOT.BIN");
                RunSceTool(scetoolRoot, scetoolExe, "-d \"" + srcEboot + "\" \"" + tmpElf + "\"");
                if (!string.Equals(Sha256File(tmpElf), expRetailElfSha, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("解密后原版 EBOOT.elf 哈希不符！");
                using (var ds = zip.GetEntry("eboot.elf.delta").Open())
                    ApplySparseDeltaToFile(tmpElf, ds);
                if (!string.Equals(Sha256File(tmpElf), expPatchedElfSha, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("修补后 EBOOT.elf 哈希校验失败！");
                string encArgs = "--sce-type=SELF --compress-data=FALSE --skip-sections=TRUE --key-revision=01 " +
                    "--self-auth-id=1010000001000003 --self-vendor-id=01000002 --self-type=APP " +
                    "--self-app-version=0001000000000000 --self-fw-version=0002004100000000 --self-add-shdrs=TRUE " +
                    "--self-ctrl-flags=0000000000000000000000000000000000000000000000000000000000000000 " +
                    "--self-cap-flags=00000000000000000000000000000000000000000000003B0000000100040000 " +
                    "--encrypt \"" + tmpElf + "\" \"" + dstEboot + "\"";
                RunSceTool(scetoolRoot, scetoolExe, encArgs);
                RunSceTool(scetoolRoot, scetoolExe, "-d \"" + dstEboot + "\" \"" + tmpRtElf + "\"");
                if (!string.Equals(Sha256File(tmpRtElf), expPatchedElfSha, StringComparison.OrdinalIgnoreCase))
                    throw new Exception("重签后 EBOOT.BIN 往返校验失败！");
                Console.WriteLine("  EBOOT.BIN 补丁与重签往返校验 PASS！");
            }
            finally
            {
                try { Directory.Delete(tmpDir, true); } catch { }
            }

            Console.WriteLine("[3/4] 写入 5 个无压缩封包汉化增量（btldata / campdata / cfdata / evdata / root）...");
            foreach (string arc in TargetArchives)
            {
                string srcA = Path.Combine(srcArcDir, arc);
                string dstA = Path.Combine(dstArcDir, arc);
                Console.Write("  处理 " + arc + " ... ");
                File.Copy(srcA, dstA, false);
                using (var ds = zip.GetEntry(arc + ".delta").Open())
                    ApplySparseDeltaToFile(dstA, ds);
                Console.WriteLine("完成");
            }

            Console.WriteLine("[4/4] 对已写入封包执行全量条目 SHA-256 读回校验...");
            var entryRx = new Regex("\\{\\s*\"archive\"\\s*:\\s*\"([^\"]+)\"\\s*,\\s*\"file\"\\s*:\\s*\"([^\"]+)\"\\s*,\\s*\"offset\"\\s*:\\s*([0-9]+)\\s*,\\s*\"orig_size\"\\s*:\\s*([0-9]+)\\s*,\\s*\"new_size\"\\s*:\\s*([0-9]+)\\s*,\\s*\"new_sha256\"\\s*:\\s*\"([^\"]+)\"");
            var byArc = new Dictionary<string, List<Tuple<string, long, int, string>>>(StringComparer.OrdinalIgnoreCase);
            foreach (Match m in entryRx.Matches(manJson))
            {
                string arc = m.Groups[1].Value;
                if (!byArc.ContainsKey(arc)) byArc[arc] = new List<Tuple<string, long, int, string>>();
                byArc[arc].Add(Tuple.Create(m.Groups[2].Value, long.Parse(m.Groups[3].Value), int.Parse(m.Groups[5].Value), m.Groups[6].Value));
            }
            int checkedCnt = 0;
            foreach (var kv in byArc)
            {
                using (var fs = File.OpenRead(Path.Combine(dstArcDir, kv.Key)))
                {
                    foreach (var t in kv.Value)
                    {
                        string got = Sha256Range(fs, t.Item2, t.Item3);
                        if (!string.Equals(got, t.Item4, StringComparison.OrdinalIgnoreCase))
                            throw new Exception("读回校验失败: " + kv.Key + ":" + t.Item1);
                        checkedCnt++;
                    }
                }
            }
            Console.WriteLine("  全部 " + checkedCnt + " 个已修改封包条目 SHA-256 读回校验 100% PASS！");
        }
    }
}
