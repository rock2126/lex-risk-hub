package org.trade.market.mt5;

import java.io.IOException;

class Connection extends SecureSocket
{
	public MT5API QC;

	public Connection(MT5API qc) {
		QC = qc;
	}

	public Connection(int user, String pass, String host, int port, String proxyHost, int proxyPort, String proxyUser, String proxyPass, MT5API qc)
	{
		QC = qc;
	}

	public Connection(Connection con)
	{
		QC = con.QC;
	}

	public void Login(boolean bDataCenter, Logger log) throws IOException {

		log.trace("Connecting to server");
		try {
			NativeAuth.validate(QC.User, QC.Password);
			Connect(QC.Host, QC.Port);
			log.trace("Socket opened " + QC.Host + ":" + QC.Port);
			SendLogin(log);
		}
		catch (IOException | RuntimeException ex)
		{
			log.trace(ex.toString());
			Close();
			throw ex;
		}
	}

	private Object SendLock = new Object();


	public final void SendPacket(byte type, OutBuf buf) throws IOException {
		SendPacket(type, buf, false);
	}

	public final void SendPacket(byte type, OutBuf buf, boolean compressed) throws IOException {
		synchronized (SendLock)
		{
			buf.CreateHeader(type, GetSendId(), compressed);
			Encryptor.EncryptPacket(buf);
			Send(buf.ToArray());
		}
	}

	public final void SendCompress(byte type, OutBuf buf) throws IOException {
		//for (int i = 303; i < 353; i++) //TODO
		//    buf.List[i] = 254;
		//var compr = new Compr().Deflate(buf.ToArray());
		byte[] compr = Compressor.compress(buf.ToArray());
		OutBuf res = new OutBuf();
		res.Add(buf.List.size());
		res.Add(compr.length);
		res.Add(compr);
		SendPacket(type, res, true);
	}


	public final InBuf RecievePacket() throws IOException {
		byte[] bytes = Receive(9);
		PacketHdr hdr = UDT.ReadStruct(bytes, 0, 9, new PacketHdr());
		byte cmd = hdr.Type;
		if (hdr.PacketSize < 0 || hdr.PacketSize > NativeAuth.MAX_FRAME)
            throw new IOException("MT5 frame exceeds size limit");
        bytes = Receive(hdr.PacketSize);
		return new InBuf(Decryptor.Decrypt(bytes, (hdr.Flags & 1) != 0), hdr);
	}

    private int nextSendId = 1;
    private int GetSendId() { return nextSendId++ & 0xffff; }

    private NativeAuth.Session authSession;
    private void SendLogin(Logger log) throws IOException {
        QC.OnConnectCall(null, ConnectProgress.SendLogin);
        try {
            authSession = NativeAuth.authenticate(Input, Output, QC.User, QC.Password);
        } catch (NativeAuth.NegotiationRequired beforeAccountProof) {
            log.trace("MT5 initial negotiation required; opening a fresh TCP connection");
            Close();
            Connect(QC.Host, QC.Port);
            authSession = LegacyAuth.authenticate(Input, Output, QC.User, QC.Password);
        }
        // Legacy replies carry explicit record revisions; extended replies use the modern parser profile.
        TradeBuild = (short)authSession.tradeBuild;
        SymBuild = (short)authSession.symbolBuild;
        Encryptor = new PackEncrypt(authSession.table);
        Decryptor = new PackDecrypt(authSession.table);
        nextSendId = authSession.nextSequence;
        QC.OnConnectCall(null, ConnectProgress.AcceptAuthorized);
        RequestTradeInfo();
    }

	public final void Disconnect() throws IOException {
		//SendEncode(new byte[] { 0xD });
		//Thread.Sleep(100);
		Close();
	}

	public final void Decompress(InBuf buf)
	{
		int realSize = buf.Int();
		int comprSize = buf.Int();
		if (realSize <= 0 || realSize > NativeAuth.MAX_FRAME || comprSize < 0 || comprSize != buf.ToBytes().length - buf.Ind)
            throw new IllegalArgumentException("Invalid MT5 compressed lengths");
        byte[] data = buf.Bytes(comprSize);
		byte[] res = Decompressor.decompress(data, realSize);
		buf.SetBuf(res);
	}

    public String ServerName;
    public byte[] ProtectKey;
    public PackDecrypt Decryptor;
    public PackEncrypt Encryptor;
    public short TradeBuild;
    public short SymBuild;
    public final void RequestTradeInfo() throws IOException {
        QC.OnConnectCall(null, ConnectProgress.RequestTradeInfo);
        if (authSession == null || authSession.extension28.length == 0)
            throw new IOException("Missing MT5 extension 28 challenge");
        if (QC.ChallengeSolver == null) throw new IOException("MT5 challenge solver is not configured");
        long confirmation = QC.ChallengeSolver.compute(authSession.extension28.clone())
            ^ NativeAuth.le(authSession.challenge).getLong() ^ QC.User ^ NativeAuth.CLIENT_BUILD;
        byte[] emptyMD5 = NativeAuth.hash("MD5", new byte[0]);
        byte[] market = new byte[44], spreads = new byte[28];
        System.arraycopy(emptyMD5,0,market,12,16);
        System.arraycopy(emptyMD5,0,market,28,16);
        System.arraycopy(emptyMD5,0,spreads,12,16);
        OutBuf buf = new OutBuf();
        boolean legacy = authSession.nextSequence == 2;
        field(buf,0x22,BitConverter.getBytesLong(legacy ? -1L : 0x3fc));
        if (legacy) field(buf,0x27,new byte[4]);
        field(buf,0x6c,NativeAuth.random(8));
        field(buf,0x16,new byte[]{1,0,0,0,0,0,0,0,0});
        field(buf,0x18,new byte[8]);
        field(buf,0x84,new byte[0]);
        // Match Portexa BuildClientDeclaration's default rather than changing identity on every connection.
        String device = "4LK8F7J843";
        String declaration = "package=9PN8D6Q4E6.net.metaquotes.MetaTrader5Terminal\tos_ver=iPadOS 27.2\tdevid="
            + device + "\tfile=MetaTrader5Terminal\tversion=6300\t\0";
        field(buf,0x7f,declaration.getBytes(java.nio.charset.StandardCharsets.UTF_16LE));
        field(buf,0x07,market);
        field(buf,0x28,spreads);
        field(buf,0x11,new byte[16]);
        field(buf,0x58,BitConverter.getBytesLong(confirmation));
        SendPacket((byte)12,buf);
    }
    static void reverse(byte[] data) {
        if (data == null) return;
        for (int i=0,j=data.length-1;i<j;i++,j--) {
            byte value=data[i]; data[i]=data[j]; data[j]=value;
        }
    }
    private static void field(OutBuf buf,int tag,byte[] data) {
        buf.ByteToBuffer((byte)tag); buf.LongToBuffer(data.length); buf.DataToBuffer(data);
    }
}
