/* The semantically distinct fifth lease field prevents either conversation
 * from receiving samples authorised for the other one. */
static int lx06_lease_scope(const char *record, const char *pending,
                           unsigned *owner, unsigned *deadline,
                           unsigned *pid, unsigned long long *when) {
    char kind[16] = "", extra;
    int n = sscanf(record,"%u %u %u %llu %15s %c",owner,deadline,pid,when,kind,&extra);
    if (n == 4)
        return !strncmp(pending,"LX06_DOUBAO_V1 ",15) && strstr(pending,"\ndoubao\n");
    if (n != 5 || strcmp(kind,"muse")) return 0;
    const char *line = strchr(pending,'\n');
    return !strncmp(pending,"LX06_MUSE_V1 ",13) && line && !strcmp(line,"\nmuse\n");
}
