# Builds pqbench against out/fastpq/libfastpq.a and out/openssl (run build/build-*.sh first).
ROOT := $(abspath ..)
include $(ROOT)/build/pins.env
FASTPQ_INC ?= $(ROOT)/third_party/crypto-notes/$(UPSTREAM_NOTE)/code/include
FASTPQ_LIB ?= $(ROOT)/out/fastpq/libfastpq.a
OPENSSL ?= $(ROOT)/out/openssl
CC ?= cc
CFLAGS ?= -O2
OUT ?= $(ROOT)/out/driver
LDLIBS = $(FASTPQ_LIB) $(OPENSSL)/lib/libcrypto.a -lpthread -lm
ifeq ($(shell uname -s),Linux)
LDLIBS += -Wl,-z,now -ldl
endif

all: $(OUT)/pqbench $(OUT)/tlsbench

$(OUT)/tlsbench: tlsbench.c $(OPENSSL)/lib/libssl.a $(OPENSSL)/lib/libcrypto.a
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -std=c11 -Wall -Wextra -I$(OPENSSL)/include -o $@ tlsbench.c $(OPENSSL)/lib/libssl.a $(OPENSSL)/lib/libcrypto.a -lpthread -lm $(if $(filter Linux,$(shell uname -s)),-ldl)

$(OUT)/pqbench: pqbench.c $(FASTPQ_LIB) $(OPENSSL)/lib/libcrypto.a
	@mkdir -p $(OUT)
	$(CC) $(CFLAGS) -std=c11 -Wall -Wextra -I$(FASTPQ_INC) -I$(OPENSSL)/include -o $@ pqbench.c $(LDLIBS)

clean:
	rm -f $(OUT)/pqbench $(OUT)/tlsbench
.PHONY: all clean
