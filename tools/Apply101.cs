using System;
using System.IO;
using System.IO.Compression;
using System.Reflection;
using System.Security.Cryptography;
using System.Net;
class Apply101 {
 static string Hash(string path){
  using(var stream=File.OpenRead(path))
  using(var sha=SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
 }
 static int Main(string[] args){
  try{
   Console.WriteLine("信赖铃音 再奏 | BLJS10023 简体中文 v1.0.1 | 仅生成覆盖文件");
   Console.WriteLine("日版原始游戏目录（包含 PS3_GAME）");
   string src=Path.GetFullPath((args.Length>0?args[0]:Console.ReadLine()).Trim().Trim('"')).TrimEnd('\\');
   Console.WriteLine("输出目录（必须为全新目录，留空使用游戏同级目录）");
   string input=(args.Length>1?args[1]:Console.ReadLine()).Trim().Trim('"');
   string dst=Path.GetFullPath(input==""?src+"-ZH101":input).TrimEnd('\\');
   if(Directory.Exists(dst)||File.Exists(dst)||dst.StartsWith(src+"\\",StringComparison.OrdinalIgnoreCase))throw new IOException("请指定原版目录以外、尚不存在的新目录。");
   string stage=dst+"-"+Guid.NewGuid().ToString("N")+".partial";
   using(var data=Assembly.GetExecutingAssembly().GetManifestResourceStream("payload"))
   using(var zip=new ZipArchive(data,ZipArchiveMode.Read))
   using(var reader=new StreamReader(zip.GetEntry("manifest").Open())){
    int count=0;
    while(!reader.EndOfStream){
     var fields=reader.ReadLine().Split('\t');
     string name=fields[0],rel="PS3_GAME/USRDIR/"+name;
     string origin=Path.Combine(src,rel),output=Path.Combine(stage,rel);
     Console.WriteLine("校验和生成 "+name);
     if(Hash(origin)!=fields[1])throw new InvalidDataException("日版原文件不匹配 "+name);
     Directory.CreateDirectory(Path.GetDirectoryName(output));
     using(var patch=zip.GetEntry(Path.GetFileName(name)).Open()){
      if(name=="EBOOT.BIN"){
       using(var fs=File.Open(output,FileMode.CreateNew,FileAccess.Write))patch.CopyTo(fs);
      }else{
       File.Copy(origin,output);
       File.SetAttributes(output,FileAttributes.Normal);
       using(var fs=File.Open(output,FileMode.Open,FileAccess.Write))
       using(var br=new BinaryReader(patch)){
        int n=IPAddress.NetworkToHostOrder(br.ReadInt32());
        for(int i=0;i<n;i++){
         long pos=IPAddress.NetworkToHostOrder(br.ReadInt64());
         int size=IPAddress.NetworkToHostOrder(br.ReadInt32());
         if(pos<fs.Position||size<=0||pos>fs.Length-size)throw new InvalidDataException(name);
         fs.Position=pos;
         byte[] part=br.ReadBytes(size);
         if(part.Length!=size)throw new EndOfStreamException();
         fs.Write(part,0,size);
        }
        if(patch.ReadByte()!=-1)throw new InvalidDataException(name);
       }
      }
     }
     if(Hash(output)!=fields[2])throw new InvalidDataException("输出校验失败 "+name);
     count++;
    }
    if(count!=6)throw new InvalidDataException();
   }
   Directory.Move(stage,dst);
   Console.WriteLine("六个文件均已通过校验。将生成的 PS3_GAME 合并到游戏副本。输出位置 "+dst);
   return 0;
  }catch(Exception ex){Console.WriteLine("未完成，请勿使用临时文件。"+ex.Message);return 1;}
  finally{if(args.Length==0){Console.WriteLine("回车退出");Console.ReadLine();}}
 }
}
