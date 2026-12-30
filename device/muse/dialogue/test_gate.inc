    /* Reuse the real datagram path. A pending record alone must not be sufficient. */
    record(LX06_ROUTE_PENDING,"LX06_MUSE_V1 23 test 1\nmuse\n");
    duplex_forward(wave);
    assert(recv(fd,got,sizeof(got),MSG_DONTWAIT)<0 && errno==EAGAIN);
    snprintf(lease,sizeof(lease),"%u %u %u 100 muse\n",pid,now_ms()+1500,pid);
    record(DUPLEX_LEASE,lease);
    duplex_forward(wave);
    assert(recv(fd,got,sizeof(got),MSG_DONTWAIT)==320 && !memcmp(got,wave,320));
    record(DOUBAO_MUTE,"1");
    duplex_forward(wave);
    assert(recv(fd,got,sizeof(got),MSG_DONTWAIT)<0 && errno==EAGAIN);
    assert(!unlink(DOUBAO_MUTE));
    const char *bad[]={"LX06_MUSE_V1 23 test 1\ndoubao\n","LX06_ROUTE_V1 23 test 1\nmuse\n",
        "LX06_DOUBAO_V1 23 test 1\ndoubao\n","LX06_MUSE_V1 23 test 1\nmuse\nextra\n"};
    for (unsigned i=0;i<sizeof(bad)/sizeof(*bad);i++){
        record(LX06_ROUTE_PENDING,bad[i]);
        duplex_forward(wave);
        assert(recv(fd,got,sizeof(got),MSG_DONTWAIT)<0 && errno==EAGAIN);
    }
    puts("LX06_MUSE_DUPLEX_GATE_OK");
