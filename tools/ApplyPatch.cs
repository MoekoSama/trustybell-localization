using System;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;

class ApplyPatch
{
    static string Hash(byte[] bytes)
    {
        using (var h = SHA256.Create())
            return BitConverter.ToString(h.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }

    static void Check(bool ok, string name)
    {
        if (!ok) throw new InvalidDataException(name);
    }

    // Ring position 4078. The linked list contains only earlier three-byte prefixes.
    internal static byte[] Pack(byte[] src)
    {
        int[] heads = new int[65536], prev = new int[4096];
        byte[] dst = new byte[src.Length + (src.Length + 7)/8];
        int p = 0, o = 0, n = src.Length;
        while (p < n)
        {
            int flag = o++;
            for (int bit = 1; bit <= 128 && p < n; bit <<= 1)
            {
                int len = 1, at = 0, limit = Math.Min(18, n-p);
                if (limit >= 3)
                {
                    int h = ((src[p]*251 + src[p+1])*251 + src[p+2]) & 65535;
                    int j = heads[h]-1;
                    for(int k=0; k<16 && j>=0 && p-j<=4096; k++)
                    {
                        int l=0;
                        while(l<limit && src[j+l]==src[p+l]) l++;
                        if(l>=3 && l>len) { len=l; at=j; if(l==limit) break; }
                        j=prev[j&4095]-1;
                    }
                }
                if(len==1) { dst[flag] |= (byte)bit; dst[o++]=src[p]; }
                else
                {
                    int slot=(at+4078)&4095;
                    dst[o++]=(byte)slot;
                    dst[o++]=(byte)(((slot>>4)&240) | (len-3));
                }
                for(int i=0;i<len;i++,p++)
                {
                    if(p+2>=n) continue;
                    int h=((src[p]*251 + src[p+1])*251 + src[p+2]) & 65535;
                    prev[p&4095]=heads[h]; heads[h]=p+1;
                }
            }
        }
        Array.Resize(ref dst,o);
        return dst;
    }

    static void CopyTree(string source, string target)
    {
        foreach(string sub in Directory.GetFileSystemEntries(source))
        {
            var attr=File.GetAttributes(sub);
            Check((attr & FileAttributes.ReparsePoint)==0, "Link: "+sub);
            string path=Path.Combine(target,Path.GetFileName(sub));
            if((attr & FileAttributes.Directory)!=0)
            {
                Directory.CreateDirectory(path);
                CopyTree(sub,path);
            }
            else
            {
                File.Copy(sub,path,false);
                File.SetAttributes(path,FileAttributes.Normal);
            }
        }
    }

    static int Main(string[] args)
    {
        if(args.Length!=3) { Console.Error.WriteLine("ApplyPatch.exe <JP game directory> <unpacked JP XEX> <new destination>"); return 2; }
        try
        {
            string src=Path.GetFullPath(args[0]).TrimEnd('\\'), dest=Path.GetFullPath(args[2]).TrimEnd('\\');
            Check(!Directory.Exists(dest) && !File.Exists(dest) && !dest.StartsWith(src+"\\",StringComparison.OrdinalIgnoreCase), "Choose a new destination outside the game folder");
            var toc=File.ReadAllBytes(Path.Combine(src,"index.vmtoc"));
            Check(Hash(toc)=="d10f411093d804cd2f3b55ba948e75be64b608bd8760d47a8ba56ce211c697b0","JP index mismatch");
            Check(Hash(File.ReadAllBytes(Path.Combine(src,"default.xex")))=="32a00e6537ff4dbb160b97f7a6e427c205ddecb1aab5f38d77d556d35cfc61ef","JP executable mismatch");
            var exe=File.ReadAllBytes(args[1]);
            Check(Hash(exe)=="c404e9ee647777275f5b1deec4af261ca3fa4b55e5645c10b7732a02fa95d50a","Unpacked executable mismatch");
            string temp=dest+".partial-"+Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(temp);
            Console.WriteLine("Building "+temp);
            CopyTree(src,temp);
            using(var zip=new ZipArchive(Assembly.GetExecutingAssembly().GetManifestResourceStream("delta")))
            {
                string[] rows;
                using(var reader=new StreamReader(zip.GetEntry("manifest.tsv").Open()))
                    rows=reader.ReadToEnd().Split('\n');
                Check(rows.Length==548,"Invalid manifest");
                int done=0;
                Parallel.ForEach(rows,new ParallelOptions{MaxDegreeOfParallelism=2},line=>{
                    var fields=line.Split('\t');
                    string name=fields[0], path=Path.Combine(temp,name);
                    int idx=int.Parse(fields[1]), size=int.Parse(fields[2]);
                    byte[] raw=exe;
                    if(idx>=0)
                    {
                        Check(Encoding.ASCII.GetString(toc,idx,32).TrimEnd('\0').Replace('\\','/').ToLowerInvariant()==name,name);
                        int length=(toc[idx+32]<<24)|(toc[idx+33]<<16)|(toc[idx+34]<<8)|toc[idx+35];
                        raw=UnpackVmtoc.Unpack(File.ReadAllBytes(path),length,toc[idx+36]);
                    }
                    Check(Hash(raw)==fields[3],"Base: "+name);
                    Array.Resize(ref raw,size);
                    lock(zip)
                    {
                        var entry=zip.GetEntry(name);
                        using(var reader=new BinaryReader(entry.Open()))
                        {
                            long remaining=entry.Length;
                            while(remaining>0)
                            {
                                int start=reader.ReadInt32(), length=reader.ReadInt32();
                                var bytes=reader.ReadBytes(length);
                                Check(bytes.Length==length,name);
                                Buffer.BlockCopy(bytes,0,raw,start,length);
                                remaining-=8+length;
                            }
                            Check(remaining==0,name);
                        }
                    }
                    Check(Hash(raw)==fields[4],"Delta: "+name);
                    if(idx>=0)
                    {
                        for(int i=0;i<4;i++) toc[idx+32+i]=(byte)(size>>(24-i*8));
                        // Match retail codec flags, including range-only opening scenes.
                        byte codec = toc[idx+36];
                        Check(codec == 2 || codec == 3, "Unexpected base codec: "+name);
                        byte[] header = new byte[256];
                        using(var input = File.OpenRead(path))
                            Check(input.Read(header,0,256)==256,name);
                        byte[] packed = RangePack.Encode(codec == 2 ? raw : Pack(raw), header);
                        Check(packed.Length <= raw.Length, "Expanded asset: "+name);
                        File.WriteAllBytes(path,packed);
                    }
                    else File.WriteAllBytes(path,raw);
                    var check=File.ReadAllBytes(path);
                    if(idx>=0) check=UnpackVmtoc.Unpack(check,size,toc[idx+36]);
                    Check(Hash(check)==fields[4],"Readback: "+name);
                    int count=Interlocked.Increment(ref done);
                    if(count%50==0 || count==548) Console.WriteLine("Verified "+count+"/548");
                });
            }
            string index=Path.Combine(temp,"index.vmtoc");
            File.WriteAllBytes(index,toc);
            Check(File.ReadAllBytes(index).SequenceEqual(toc),"Index readback");
            Directory.Move(temp,dest);
            Console.WriteLine("Ready: "+dest);
            return 0;
        }
        catch(Exception ex) {Console.Error.WriteLine(ex.GetBaseException().Message);return 1;}
    }
}
