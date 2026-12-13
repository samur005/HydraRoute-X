package main

import (
	"encoding/json"
	"errors"
	"io"
	"net"
	"net/url"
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
	return p, p.validate()
}

func (p neoProfile) validate() error {
	host, port, err := net.SplitHostPort(p.Peer)
	n, portErr := strconv.Atoi(port)
	if err != nil || portErr != nil || n < 1 || n > 65535 || host == "" ||
		strings.ContainsAny(host, " \t\r\n/\\@?#") || strings.TrimSpace(p.Hashes) == "" ||
		strings.ContainsAny(p.Hashes, "\r\n\x00") || strings.TrimSpace(p.Password) == "" ||
		strings.ContainsAny(p.Password, "\r\n\x00") {
		return errors.New("profile requires peer host:port, hashes and password")
	}
	if p.Workers < 0 || p.Workers > 108 || (p.Obfs != "" && p.Obfs != "audio" && p.Obfs != "video") {
		return errors.New("profile has invalid worker count or obfuscation mode")
	}
	return nil
}

func importNeoLink(dest string, source io.Reader) error {
	data, err := io.ReadAll(io.LimitReader(source, 16385))
	if err != nil || len(data) > 16384 {
		return errors.New("invalid or oversized qWDTT link")
	}
	raw := strings.TrimSpace(string(data))
	if strings.ContainsAny(raw, "\r\n\x00") {
		return errors.New("provide one qWDTT link")
	}
	u, err := url.Parse(raw)
	if err != nil || strings.ToLower(u.Scheme) != "qwdtt" || u.User != nil {
		return errors.New("unsupported or malformed qWDTT link")
	}
	q, err := url.ParseQuery(u.RawQuery)
	if err != nil || len(q) > 40 {
		return errors.New("invalid qWDTT parameters")
	}
	fields := make(map[string]string, len(q))
	for k, v := range q {
		lk := strings.ToLower(k)
		if _, ok := fields[lk]; ok || len(v) != 1 {
			return errors.New("duplicated qWDTT field")
		}
		fields[lk] = v[0]
	}
	pick := func(names ...string) string {
		for _, name := range names {
			if v, ok := fields[name]; ok {
				return v
			}
		}
		return ""
	}
	boolean := func(s string) (bool, error) {
		switch strings.ToLower(s) {
		case "1", "true":
			return true, nil
		case "", "0", "false":
			return false, nil
		}
		return false, errors.New("invalid qWDTT option")
	}
	p := neoProfile{Peer: pick("peer", "server", "host"), Hashes: pick("hashes", "hash", "vk"), Password: pick("pass", "password", "psk"), Obfs: strings.ToLower(pick("obfs"))}
	if v := pick("workers", "n"); v != "" {
		p.Workers, err = strconv.Atoi(v)
		if err != nil {
			return errors.New("invalid worker count")
		}
	}
	if p.TurnTCP, err = boolean(pick("turntcp", "turn-tcp")); err != nil {
		return err
	}
	if p.NoTLS, err = boolean(pick("notls")); err != nil {
		return err
	}
	if err := p.validate(); err != nil {
		return err
	}
	enc, err := json.MarshalIndent(p, "", "  ")
	if err != nil || len(enc) > 16383 {
		return errors.New("profile cannot be encoded")
	}
	f, err := os.OpenFile(dest, os.O_WRONLY|os.O_CREATE|os.O_EXCL, 0600)
	if err != nil {
		return errors.New("cannot create new profile; existing files are not overwritten")
	}
	_, err = f.Write(append(enc, '\n'))
	fin := f.Close()
	if err != nil || fin != nil {
		return errors.New("profile write failed")
	}
	return nil
}
