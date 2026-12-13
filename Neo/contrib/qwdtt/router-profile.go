package main

import (
	"encoding/json"
	"errors"
	"io"
	"net"
	"os"
	"strconv"
	"strings"
)

type neoProfile struct {
	Peer     string `json:"peer"`
	Hashes   string `json:"hashes"`
	Password string `json:"password"`
	Workers  int    `json:"workers,omitempty"`
	Obfs     string `json:"obfs,omitempty"`
	TurnTCP  bool   `json:"turn_tcp,omitempty"`
	NoTLS    bool   `json:"no_tls,omitempty"`
}

func readNeoProfile(path string) (neoProfile, error) {
	var p neoProfile
	f, err := os.Open(path)
	if err != nil {
		return p, errors.New("profile cannot be opened")
	}
	defer f.Close()
	st, err := f.Stat()
	if err != nil || !st.Mode().IsRegular() || st.Mode().Perm()&0077 != 0 || st.Size() > 16384 {
		return p, errors.New("profile must be a regular file, at most 16 KiB, with mode 0600 or stricter")
	}
	d := json.NewDecoder(f)
	d.DisallowUnknownFields()
	if d.Decode(&p) != nil {
		return p, errors.New("invalid profile JSON")
	}
	var extra any
	if d.Decode(&extra) != io.EOF {
		return p, errors.New("trailing profile data")
	}
	host, port, err := net.SplitHostPort(p.Peer)
	n, portErr := strconv.Atoi(port)
	if err != nil || portErr != nil || n < 1 || n > 65535 || host == "" ||
		strings.ContainsAny(host, " \t\r\n/\\@?#") || strings.TrimSpace(p.Hashes) == "" ||
		strings.ContainsAny(p.Hashes, "\r\n\x00") || strings.TrimSpace(p.Password) == "" ||
		strings.ContainsAny(p.Password, "\r\n\x00") {
		return p, errors.New("profile requires peer host:port, hashes and password")
	}
	if p.Workers < 0 || p.Workers > 108 || (p.Obfs != "" && p.Obfs != "audio" && p.Obfs != "video") {
		return p, errors.New("profile has invalid worker count or obfuscation mode")
	}
	return p, nil
}
