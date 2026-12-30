// Shared transport for the four MIs and the independent producer/observer.
// All mapping, including header selection and routing, belongs to the worker.
#include "bus.h"
#include <solclient/solClient.h>
#include <solclient/solClientMsg.h>
#include <json-c/json.h>
#include <pthread.h>
#include <inttypes.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

#define CHECK(test) do { if (!(test)) { \
    fprintf(stderr, "MI failure at %s:%d (%s)\n", __FILE__, __LINE__, #test); exit(2); \
} } while (0)
#define SDK(call) do { solClient_returnCode_t rc_ = (call); if (rc_ != SOLCLIENT_OK) { \
    const solClient_errorInfo_t *e_ = solClient_getLastErrorInfo(); \
    fprintf(stderr, "%s: %s (%s)\n", #call, solClient_returnCodeToString(rc_), e_ ? e_->errorStr : ""); exit(2); \
} } while (0)
#define CAP 512
#define JSON_OPTS (JSON_C_TO_STRING_PLAIN | JSON_C_TO_STRING_NOSLASHESCAPE)

static solClient_opaqueContext_pt ctx;
static solClient_opaqueSession_pt session;
static solClient_opaqueFlow_pt flow;
static pthread_mutex_t lock = PTHREAD_MUTEX_INITIALIZER;
static pthread_cond_t ready = PTHREAD_COND_INITIALIZER;
static solClient_opaqueMsg_pt inbox[CAP];
static size_t read_at, write_at;
static int failed, probe;
static uint64_t sent, confirmed, accepted;
static solClient_msgId_t current;
static char app_id[256];
static int have_input;

// A correlation tag stays valid until the consumer thread reaps that precise ACK.
typedef struct {
    solClient_msgId_t original;
    int busy, done;
} Ticket;
static Ticket tickets[CAP];
static Ticket *returned[CAP];
static size_t ack_head, ack_tail;

uint64_t mi_now(void) {
    struct timespec ts;
    CHECK(clock_gettime(CLOCK_MONOTONIC, &ts) == 0);
    return (uint64_t)ts.tv_sec * 1000000000 + ts.tv_nsec;
}

static void failure(const char *reason) {
    fprintf(stderr, "Solace transport event: %s\n", reason ? reason : "unknown");
    pthread_mutex_lock(&lock);
    failed = 1;
    pthread_cond_signal(&ready);
    pthread_mutex_unlock(&lock);
}

static void session_event(solClient_opaqueSession_pt s, solClient_session_eventCallbackInfo_pt e, void *u) {
    (void)s; (void)u;
    if (e->sessionEvent == SOLCLIENT_SESSION_EVENT_ACKNOWLEDGEMENT) {
        Ticket *t = e->correlation_p;
        pthread_mutex_lock(&lock);
        if (!t || !t->busy || t->done || ack_tail-ack_head >= CAP) failed = 1;
        else {
            t->done = 1;
            returned[ack_tail++ % CAP] = t;
        }
        pthread_cond_signal(&ready);
        pthread_mutex_unlock(&lock);
    } else if (e->sessionEvent == SOLCLIENT_SESSION_EVENT_REJECTED_MSG_ERROR ||
               e->sessionEvent == SOLCLIENT_SESSION_EVENT_DOWN_ERROR) failure(e->info_p);
}

static void flow_event(solClient_opaqueFlow_pt f, solClient_flow_eventCallbackInfo_pt e, void *u) {
    (void)f; (void)u;
    if (e->flowEvent == SOLCLIENT_FLOW_EVENT_DOWN_ERROR ||
        e->flowEvent == SOLCLIENT_FLOW_EVENT_BIND_FAILED_ERROR) failure(e->info_p);
}

static solClient_rxMsgCallback_returnCode_t receive_callback(solClient_opaqueFlow_pt f,
        solClient_opaqueMsg_pt msg, void *u) {
    (void)f; (void)u;
    pthread_mutex_lock(&lock);
    int full = write_at-read_at >= CAP;
    if (full) failed = 1;
    else inbox[write_at++ % CAP] = msg;
    pthread_cond_signal(&ready);
    pthread_mutex_unlock(&lock);
    return full ? SOLCLIENT_CALLBACK_OK : SOLCLIENT_CALLBACK_TAKE_MSG;
}

static solClient_rxMsgCallback_returnCode_t unexpected_direct(solClient_opaqueSession_pt s,
        solClient_opaqueMsg_pt msg, void *u) {
    (void)s; (void)msg; (void)u;
    failure("unexpected direct message on guaranteed session");
    return SOLCLIENT_CALLBACK_OK;
}

static int connect_flow(const char *topic, uint32_t port) {
    CHECK(port > 0 && port <= 65535);
    char host[64];
    snprintf(host,sizeof host,"tcp://127.0.0.1:%u",port);
    SDK(solClient_initialize(SOLCLIENT_LOG_ERROR,NULL));
    solClient_context_createFuncInfo_t ci = SOLCLIENT_CONTEXT_CREATEFUNC_INITIALIZER;
    SDK(solClient_context_create(SOLCLIENT_CONTEXT_PROPS_DEFAULT_WITH_CREATE_THREAD,&ctx,&ci,sizeof ci));
    solClient_session_createFuncInfo_t si = {0};
    si.eventInfo.callback_p = session_event;
    si.rxMsgInfo.callback_p = unexpected_direct;
    char *sp[] = {
        SOLCLIENT_SESSION_PROP_HOST,host,
        SOLCLIENT_SESSION_PROP_VPN_NAME,"default",
        SOLCLIENT_SESSION_PROP_USERNAME,"default",
        SOLCLIENT_SESSION_PROP_RECONNECT_RETRIES,"0",
        SOLCLIENT_SESSION_PROP_PUB_WINDOW_SIZE,"128",
        SOLCLIENT_SESSION_PROP_ACK_EVENT_MODE,SOLCLIENT_SESSION_PROP_ACK_EVENT_MODE_PER_MSG,
        NULL
    };
    SDK(solClient_session_create(sp,ctx,&session,&si,sizeof si));
    SDK(solClient_session_connect(session));
    solClient_flow_createFuncInfo_t fi = {0};
    fi.rxMsgInfo.callback_p = receive_callback;
    fi.eventInfo.callback_p = flow_event;
    char *fp[] = {
        SOLCLIENT_FLOW_PROP_BIND_ENTITY_ID,SOLCLIENT_FLOW_PROP_BIND_ENTITY_QUEUE,
        SOLCLIENT_FLOW_PROP_BIND_ENTITY_DURABLE,SOLCLIENT_PROP_DISABLE_VAL,
        SOLCLIENT_FLOW_PROP_BIND_BLOCKING,SOLCLIENT_PROP_ENABLE_VAL,
        SOLCLIENT_FLOW_PROP_ACKMODE,SOLCLIENT_FLOW_PROP_ACKMODE_CLIENT,
        SOLCLIENT_FLOW_PROP_MAX_UNACKED_MESSAGES,"128",
        NULL
    };
    SDK(solClient_session_createFlow(fp,session,&flow,&fi,sizeof fi));
    SDK(solClient_flow_topicSubscribeWithDispatch(flow,SOLCLIENT_SUBSCRIBE_FLAGS_WAITFORCONFIRM,topic,NULL,NULL));
    return 0;
}

static int valid_topic(const char *topic) {
    size_t n = strlen(topic);
    return n && n <= 250 && topic[0]!='/' && topic[n-1]!='/' && strstr(topic,"//")==NULL &&
        n == strspn(topic,"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-/");
}

int32_t mi_open(const uint8_t *topic, size_t size, uint32_t port) {
    char name[251];
    CHECK(size>0 && size<sizeof name && !memchr(topic,0,size));
    memcpy(name,topic,size);
    name[size]=0;
    CHECK(valid_topic(name) && strncmp(name,"mi/",3)!=0);
    connect_flow(name,port);
    puts("READY");
    fflush(stdout);
    return 0;
}

int mi_probe_open(uint32_t port) {
    probe=1;
    return connect_flow("mi/>",port);
}

// pump() is called on the application thread. SDK callbacks never block on I/O.
// The original input is acknowledged only after the broker accepts its output.
enum Wait { AVAILABLE, MESSAGE, DRAIN };
static solClient_opaqueMsg_pt pump(enum Wait mode) {
    struct timespec deadline;
    CHECK(clock_gettime(CLOCK_REALTIME,&deadline)==0);
    deadline.tv_sec+=30;
    for (;;) {
        pthread_mutex_lock(&lock);
        CHECK(!failed);
        if (ack_head != ack_tail) {
            Ticket *t=returned[ack_head++ % CAP];
            solClient_msgId_t id=t->original;
            t->busy=0;
            confirmed++;
            pthread_mutex_unlock(&lock);
            if (!probe) {
                SDK(solClient_flow_sendAck(flow,id));
                accepted++;
            }
            continue;
        }
        if (mode==MESSAGE && read_at != write_at) {
            solClient_opaqueMsg_pt msg=inbox[read_at++ % CAP];
            pthread_mutex_unlock(&lock);
            return msg;
        }
        if (mode==AVAILABLE || (mode==DRAIN && sent==confirmed)) {
            pthread_mutex_unlock(&lock);
            return NULL;
        }
        int rc=pthread_cond_timedwait(&ready,&lock,&deadline);
        pthread_mutex_unlock(&lock);
        if (rc==ETIMEDOUT) {
            fprintf(stderr,"Timeout, published=%"PRIu64" confirmed=%"PRIu64" inputs acknowledged=%"PRIu64"\n",
                    sent,confirmed,accepted);
            exit(3);
        }
        CHECK(rc==0);
    }
}

static const char *string_value(struct json_object *v) {
    CHECK(json_object_is_type(v,json_type_string));
    const char *text=json_object_get_string(v);
    CHECK(strlen(text)==(size_t)json_object_get_string_len(v));
    return text;
}

static void publish(const char *bytes, size_t length, const char *override, const char *id) {
    CHECK(length>0 && length<MI_CAP);
    struct json_tokener *parser=json_tokener_new_ex(128);
    CHECK(parser);
    struct json_object *obj=json_tokener_parse_ex(parser,bytes,(int)length);
    CHECK(json_tokener_get_error(parser)==json_tokener_success && json_tokener_get_parse_end(parser)==length);
    json_tokener_free(parser);
    struct json_object *headers=json_object_object_get(obj,"headers");
    struct json_object *body=json_object_object_get(obj,"payload");
    CHECK(json_object_is_type(headers,json_type_object) && json_object_is_type(body,json_type_object));
    const char *topic=override ? override : string_value(json_object_object_get(obj,"topic"));
    CHECK(valid_topic(topic) && (override || strncmp(topic,"mi/",3)==0));
    solClient_destination_t dest={SOLCLIENT_TOPIC_DESTINATION,topic};
    solClient_opaqueMsg_pt msg=NULL;
    SDK(solClient_msg_alloc(&msg));
    SDK(solClient_msg_setDeliveryMode(msg,SOLCLIENT_DELIVERY_MODE_PERSISTENT));
    SDK(solClient_msg_setDestination(msg,&dest,sizeof dest));
    SDK(solClient_msg_setApplicationMessageId(msg,id));
    SDK(solClient_msg_setBinaryAttachmentString(msg,json_object_to_json_string_ext(body,JSON_OPTS)));
    solClient_opaqueContainer_pt map=NULL;
    SDK(solClient_msg_createUserPropertyMap(msg,&map,8192));
    json_object_object_foreach(headers,key,value) {
        const char *v=string_value(value);
        SDK(solClient_container_addString(map,v,key));
        if (strcmp(key,"correlationId")==0) SDK(solClient_msg_setCorrelationId(msg,v));
    }
    SDK(solClient_container_closeMapStream(&map));
    pump(AVAILABLE);
    Ticket *t=&tickets[sent % CAP];
    pthread_mutex_lock(&lock);
    CHECK(!t->busy);
    *t=(Ticket){current,1,0};
    pthread_mutex_unlock(&lock);
    SDK(solClient_msg_setCorrelationTagPtr(msg,t,sizeof *t));
    SDK(solClient_session_sendMsg(session,msg));
    sent++;
    SDK(solClient_msg_free(&msg));
    json_object_put(obj);
}

static int unpack(solClient_opaqueMsg_pt msg, uint8_t *out, size_t capacity) {
    solClient_destination_t dest;
    solClient_uint32_t mode;
    const char *id=NULL, *body=NULL, *cid=NULL;
    SDK(solClient_msg_getDeliveryMode(msg,&mode));
    CHECK(mode==SOLCLIENT_DELIVERY_MODE_PERSISTENT);
    SDK(solClient_msg_getMsgId(msg,&current));
    SDK(solClient_msg_getApplicationMessageId(msg,&id));
    CHECK(id && strlen(id)<sizeof app_id);
    strcpy(app_id,id);
    SDK(solClient_msg_getDestination(msg,&dest,sizeof dest));
    CHECK(dest.destType==SOLCLIENT_TOPIC_DESTINATION && valid_topic(dest.dest));
    SDK(solClient_msg_getBinaryAttachmentString(msg,&body));
    solClient_opaqueContainer_pt map=NULL;
    SDK(solClient_msg_getUserPropertyMap(msg,&map));
    struct json_object *headers=json_object_new_object();
    solClient_field_t field;
    const char *key;
    solClient_returnCode_t rc;
    while ((rc=solClient_container_getNextField(map,&field,sizeof field,&key))==SOLCLIENT_OK) {
        CHECK(field.type==SOLCLIENT_STRING && key && field.value.string);
        CHECK(json_object_object_add(headers,key,json_object_new_string(field.value.string))==0);
    }
    CHECK(rc==SOLCLIENT_EOS);
    SDK(solClient_container_closeMapStream(&map));
    struct json_object *mapped=json_object_object_get(headers,"correlationId");
    rc=solClient_msg_getCorrelationId(msg,&cid);
    if (mapped) CHECK(rc==SOLCLIENT_OK && cid && strcmp(cid,string_value(mapped))==0);
    else CHECK(rc==SOLCLIENT_NOT_FOUND);
    const char *props=json_object_to_json_string_ext(headers,JSON_OPTS);
    int len=probe ? snprintf((char *)out,capacity,"{\"topic\":\"%s\",\"headers\":%s,\"payload\":%s}",dest.dest,props,body)
                  : snprintf((char *)out,capacity,"{\"headers\":%s,\"payload\":%s}",props,body);
    json_object_put(headers);
    CHECK(len>0 && (size_t)len<capacity);
    return len;
}

int32_t mi_receive(uint8_t *out, size_t capacity) {
    CHECK(!probe && !have_input);
    solClient_opaqueMsg_pt msg=pump(MESSAGE);
    int len=unpack(msg,out,capacity);
    SDK(solClient_msg_free(&msg));
    have_input=1;
    return len;
}

int32_t mi_publish(const uint8_t *data,size_t size) {
    CHECK(!probe && have_input);
    publish((const char *)data,size,NULL,app_id);
    have_input=0;
    return 0;
}

void mi_inject(const char *topic,const char *input,uint64_t id) {
    CHECK(probe);
    char tag[32];
    snprintf(tag,sizeof tag,"%"PRIu64,id);
    publish(input,strlen(input),topic,tag);
}

uint64_t mi_collect(uint64_t id,const char *expected,int echo) {
    CHECK(probe);
    solClient_opaqueMsg_pt msg=pump(MESSAGE);
    uint64_t now=mi_now();
    uint8_t actual[MI_CAP];
    unpack(msg,actual,sizeof actual);
    char tag[32];
    snprintf(tag,sizeof tag,"%"PRIu64,id);
    CHECK(strcmp(tag,app_id)==0);
    if (strcmp((char *)actual,expected)!=0) {
        fprintf(stderr,"Mismatch at %"PRIu64"\nExpected %.900s\nReceived %.900s\n",id,expected,actual);
        exit(4);
    }
    if (echo) puts((char *)actual);
    SDK(solClient_flow_sendAck(flow,current));
    accepted++;
    SDK(solClient_msg_free(&msg));
    return now;
}

uint64_t mi_confirm(void) {
    pump(DRAIN);
    return confirmed;
}

int32_t mi_finish(void) {
    CHECK(!have_input);
    CHECK(mi_confirm()==sent && sent==accepted);
    SDK(solClient_flow_destroy(&flow));
    SDK(solClient_session_destroy(&session));
    SDK(solClient_context_destroy(&ctx));
    solClient_cleanup();
    if (!probe) printf("CLOSED %"PRIu64" %"PRIu64" %"PRIu64"\n",sent,confirmed,accepted);
    return 0;
}
