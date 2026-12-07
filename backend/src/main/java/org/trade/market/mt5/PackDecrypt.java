package org.trade.market.mt5;

/** Portexa rolling payload decoder; state advances across frames, independently of outbound state. */
public class PackDecrypt {
    private byte previous;
    private int offset;
    private final byte[] table;
    public PackDecrypt(byte[] key) { table=key.clone(); }
    public final byte[] Decrypt(byte[] data) { return Decrypt(data,false); }
    public final byte[] Decrypt(byte[] data, boolean compressed) {
        int size=data.length, split=compressed && size>=2 ? (size+1)/2 : size;
        byte[] result=data.clone(); byte backward=0;
        for(int i=size-1;i>=split;i--) {
            backward=(byte)((backward^data[i])-table[(offset+i)%table.length]);
            result[i-1]=backward;
        }
        byte prev=previous;
        for(int i=0;i<split;i++) {
            prev=(byte)((table[(offset+i)%table.length]+prev)^data[i]); result[i]=prev;
        }
        if(split<size) {
            result[size-1]=0;
            if(prev==backward) prev=0;
            else for(int i=split;i<size;i++) {
                byte oldBackward=backward; backward=result[i];
                prev=(byte)((byte)(table[(offset+i)%table.length]+oldBackward)
                    ^ (byte)(table[(offset+i)%table.length]+prev) ^ backward);
                result[i]=prev;
            }
        }
        offset=(offset+size)%table.length; previous=prev;
        return result;
    }
}
