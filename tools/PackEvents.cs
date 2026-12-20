using System;
using System.IO;
using System.Linq;

// Reuse the native installer codec, then independently read the staged asset back.
class PackEvents
{
    static void Main(string[] args)
    {
        var root = Path.GetFullPath(args[0]);
        foreach(string path in Directory.GetFiles(root,"*.e",SearchOption.AllDirectories).Concat(Directory.GetFiles(root,"*.fnt")))
        {
            var rel = path.Substring(root.Length+1);
            var original = File.ReadAllBytes(Path.Combine(args[1],rel));
            var raw = File.ReadAllBytes(path);
            var result = RangePack.Encode(ApplyPatch.Pack(raw),original);
            if (result.Length > raw.Length || ((result.Length+4095)/4096)*4096 > raw.Length)
                throw new InvalidDataException(rel);
            var target = Path.Combine(args[2],rel);
            Directory.CreateDirectory(Path.GetDirectoryName(target));
            File.WriteAllBytes(target,result);
            if (!UnpackVmtoc.Unpack(File.ReadAllBytes(target),raw.Length,3).SequenceEqual(raw))
                throw new InvalidDataException(rel);
            Console.WriteLine("{0} {1}",rel,result.Length);
        }
    }
}
