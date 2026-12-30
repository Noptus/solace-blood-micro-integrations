// Separate, single-threaded producer/observer. Never loads a transform or calls an MI directly.
#include "bus.h"
#include <inttypes.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

typedef struct {
    char **lines;
    size_t count;
} Rows;
static Rows input, expected;
static const char *topic;
static uint64_t serial;

static Rows read_rows(const char *file) {
    FILE *f=fopen(file,"r");
    if (!f) { perror(file); exit(1); }
    Rows rows={0};
    size_t cap=0;
    char *line=NULL;
    ssize_t len;
    while ((len=getline(&line,&cap,f))>=0) {
        while (len && (line[len-1]=='\r' || line[len-1]=='\n')) line[--len]=0;
        if (len<=0 || len>=MI_CAP || strlen(line)!=(size_t)len) exit(1);
        rows.lines=realloc(rows.lines,(rows.count+1)*sizeof(*rows.lines));
        if (!rows.lines || !(rows.lines[rows.count++]=strdup(line))) exit(1);
    }
    free(line);
    if (!rows.count || ferror(f)) exit(1);
    fclose(f);
    return rows;
}

static void cycle(int batch,int n,int timed,int echo) {
    if (n<=0 || n%batch || batch>32) exit(1);
    uint64_t *times=calloc(n,sizeof(*times)), start[32], previous=mi_confirm();
    if (!times) exit(1);
    uint64_t begin=mi_now();
    for (int i=0;i<n;i+=batch) {
        for (int j=0;j<batch;j++) {
            start[j]=mi_now();
            mi_inject(topic,input.lines[(i+j)%input.count],serial+j);
        }
        for (int j=0;j<batch;j++)
            times[i+j]=mi_collect(serial+j,expected.lines[(i+j)%input.count],echo)-start[j];
        serial+=batch;
    }
    uint64_t elapsed=mi_now()-begin;
    uint64_t acks=mi_confirm()-previous;
    if (acks!=(uint64_t)n) exit(2);
    if (timed) {
        printf("{\"batch\":%d,\"n\":%d,\"ns\":%"PRIu64",\"input_confirms\":%"PRIu64",\"times\":[",
                batch,n,elapsed,acks);
        for (int i=0;i<n;i++) printf("%s%"PRIu64,i?",":"",times[i]);
        puts("]}");
    }
    free(times);
}

int main(int argc,char **argv) {
    if (argc!=6) {
        fprintf(stderr,"usage: mi-probe TOPIC PORT INPUT EXPECTED {demo|COUNT}\n");
        return 1;
    }
    topic=argv[1];
    input=read_rows(argv[3]);
    expected=read_rows(argv[4]);
    if (input.count!=expected.count) return 1;
    mi_probe_open((uint32_t)strtoul(argv[2],NULL,10));
    if (!strcmp(argv[5],"demo")) cycle(1,(int)input.count,0,1);
    else {
        int n=atoi(argv[5]);
        if (n<32 || n>100000 || n%32) return 1;
        cycle(32,256,0,0);
        cycle(1,128,0,0);
        cycle(1,n,1,0);
        cycle(32,4*n,1,0);
    }
    mi_finish();
    for (size_t i=0;i<input.count;i++) {
        free(input.lines[i]); free(expected.lines[i]);
    }
    free(input.lines); free(expected.lines);
    return 0;
}
