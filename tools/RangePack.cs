using System;
using System.IO;

internal static class RangePack
{
    // Mirror the game's two separate normalization loops before each symbol.
    internal static byte[] Encode(byte[] raw, byte[] reference)
    {
        uint[] cumulative = new uint[257];
        for(int i=0; i<256; ++i) cumulative[i+1] = cumulative[i] + reference[i];
        uint total = cumulative[256];
        if(total == 0 || total > 8204) throw new InvalidDataException("Invalid frequency total");
        using(var output = new MemoryStream(raw.Length))
        {
            output.Write(reference,0,256);
            uint low = 0, range = uint.MaxValue;
            unchecked
            {
                // Normalize once after the final symbol before flushing the four-byte tail.
                for (int i=0; i<=raw.Length; i++)
                {

                    while(((low + range) ^ low) < 0x1000000u)
                    {
                        output.WriteByte((byte)(low >> 24));
                        low <<= 8;
                        range <<= 8;
                    }
                    while(range < 0x2000u)
                    {
                        output.WriteByte((byte)(low >> 24));
                        low <<= 8;
                        range = (0u - low) & 0x1FFF00u;
                        if(range == 0) throw new InvalidDataException("Empty interval");
                    }
                    if(i == raw.Length) break;
                    byte symbol = raw[i];
                    if(reference[symbol] == 0) throw new InvalidDataException("Missing symbol");
                    uint unit = range / total;
                    if(unit == 0) throw new InvalidDataException("Invalid interval");
                    low += cumulative[symbol] * unit;
                    range = reference[symbol] * unit;
                }
                for(int i=0; i<4; ++i)
                {
                    output.WriteByte((byte)(low >> 24));
                    low <<= 8;
                }
            }
            return output.ToArray();
        }
    }
}
