using System;
using System.IO;
using System.Linq;

class VerifyOpening
{
    static void Main(string[] args)
    {
        foreach (string f in Directory.GetFiles(Path.Combine(args[0],"cfdata"),"e0020*.e"))
        {
            string rel = Path.Combine("cfdata",Path.GetFileName(f));
            if(rel.EndsWith("_020.e")) continue;
            byte[] original=File.ReadAllBytes(f);
            byte[] old=File.ReadAllBytes(Path.Combine(args[1],rel));
            byte[] raw=File.ReadAllBytes(Path.Combine(args[2],rel));
            byte[] stock=RangePack.Encode(UnpackVmtoc.Unpack(original,raw.Length,2),original);
            byte[] next=RangePack.Encode(raw,original);
            if(!old.Any() || !UnpackVmtoc.Unpack(old,raw.Length,1).SequenceEqual(raw) ||
               !UnpackVmtoc.Unpack(next,raw.Length,2).SequenceEqual(raw) || next.Length>=raw.Length)
                throw new InvalidDataException(rel);
            int i=0;
            while(i<Math.Min(original.Length,stock.Length) && original[i]==stock[i]) i++;
            Console.WriteLine("{0} JP={1} rebuilt={2} common={3} old={4} new={5} decoded={6}",rel,original.Length,stock.Length,i,old.Length,next.Length,raw.Length);
            Directory.CreateDirectory(Path.Combine(args[3],"cfdata"));
            File.WriteAllBytes(Path.Combine(args[3],rel),next);
        }
    }
}
