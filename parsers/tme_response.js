var ae = {
            type: "GET",
            data: {},
            dataType: "json",
            beforeSend: null,
            success: null,
            error: null,
            complete: null,
            accepts: {
                script: "text/javascript, application/javascript, application/x-javascript",
                json: "application/json",
                xml: "application/xml, text/xml",
                html: "text/html",
                text: "text/plain",
                arraybuffer: "application/octet-stream"
            },
            crossDomain: !0,
            time: 0
        }
          , se = function(e, t) {
            return void 0 === t && (t = !1),
            ee(void 0, void 0, void 0, regeneratorRuntime.mark((function n() {
                var r, i, o, a, s, u, c, l, A, f, h, g;
                return regeneratorRuntime.wrap((function(n) {
                    for (; ; )
                        switch (n.prev = n.next) {
                        case 0:
                            if (r = N(!0, {}, ae, e),
                            i = r.needSign && -1 !== r.url.indexOf("cgi-bin/musicu.fcg") && Y.isBrowser,
                            o = r.dataType.toLowerCase(),
                            r.url = z({
                                _: Date.now()
                            }, r.url),
                            "GET" === r.type.toUpperCase() ? (r.url = z(r.data, r.url),
                            r.data = void 0) : "string" === typeof r.data || r.data instanceof FormData || (r.data = JSON.stringify(r.data)),
                            a = r.data,
                            s = new XMLHttpRequest,
                            !i) {
                                n.next = 19;
                                break
                            }
                            return n.next = 10,
                            ie.getSecuritySign(r.data);
                        case 10:
                            return u = n.sent,
                            n.next = 13,
                            re.encrypt(r.data);
                        case 13:
                            r.data = n.sent,
                            r.url = r.url.replace("cgi-bin/musicu.fcg", "cgi-bin/musics.fcg"),
                            r.url = z({
                                encoding: "ag-1",
                                sign: u
                            }, r.url),
                            r.contentType = "text/plain",
                            s.responseType = "arraybuffer",
                            o = "arraybuffer";
                        case 19:
                            return c = ae.accepts[o],
                            l = {},
                            A = /^([\w-]+:)\/\//.test(r.url) ? RegExp.$1 : window.location.protocol,
                            l.Accept = c || "*/*",
                            r.crossDomain || ((h = document.createElement("a")).href = r.url,
                            r.crossDomain = oe.protocol + "//" + oe.host !== h.protocol + "//" + h.host,
                            l["X-Requested-With"] = "XMLHttpRequest"),
                            r.mimeType && ((c = r.mimeType).indexOf(",") > -1 && (g = c.split(",", 2),
                            c = g[0]),
                            s.overrideMimeType && s.overrideMimeType(c)),
                            (r.contentType || r.data && "GET" !== r.type.toUpperCase() && !(r.data instanceof FormData)) && (l["Content-Type"] = r.contentType || "application/x-www-form-urlencoded"),
                            l = Object.assign(l, r.headers),
                            n.abrupt("return", new Promise((function(e, n) {
                                s.onreadystatechange = function() {
                                    if (4 === s.readyState) {
                                        clearTimeout(f);
                                        var o = null
                                          , u = null;
                                        if (s.status >= 200 && s.status <= 300 || 304 === s.status || 0 === s.status && "file:" === A) {
                                            var l = c || s.getResponseHeader("content-type");
                                            try {
                                                /^(?:text|application)\/xml/i.test(l) ? u = s.responseXML : "application/json" === l ? u = /^\s*$/.test(s.responseText) ? null : JSON.parse(s.responseText) : "application/octet-stream" === l ? 2001 === (u = i ? JSON.parse(re.decrypt(s.response)) : s.response).code && te({
                                                    param: a,
                                                    result: JSON.stringify(u),
                                                    encParam: r.data,
                                                    isRetry: t
                                                }) : u = s.responseText
                                            } catch (Ei) {
                                                o = Ei
                                            }
                                            o ? n({
                                                error: o,
                                                xhr: s
                                            }) : e({
                                                result: u,
                                                xhr: s
                                            })
                                        } else
                                            n({
                                                error: o,
                                                xhr: s
                                            })
                                    }
                                }
                                ,
                                r.beforeSend && !1 === r.beforeSend() ? s.abort() : (s.open(r.type, r.url, r.async || !0, r.username, r.password),
                                r.withCredentials && (s.withCredentials = !0),
                                Object.keys(l).forEach((function(e) {
                                    s.setRequestHeader(e, l[e])
                                }
                                )),
                                r.time > 0 && (f = setTimeout((function() {
                                    s.abort()
                                }
                                ), r.time)),
                                s.send(r.data || null))
                            }
                            )));
                        case 28:
                        case "end":
                            return n.stop()
                        }
                }
                ), n)
            }
            )))
        }
          , ue = function(e) {
            var t = new Image
              , n = function() {
                t.onload = null,
                t.onerror = null,
                t.onabort = null,
                t = null
            };
            setTimeout((function() {
                t.onload = n,
                t.onerror = n,
                t.onabort = n,
                t.src = e
            }
            ))
        }
          , ce = function(e, t, n, r) {
            var i;
            e && (r && "function" === typeof navigator.sendBeacon ? navigator.sendBeacon(e, t ? K(t) : null) : (t && (e = z(t, e)),
            n ? ue(e) : "function" === typeof (i = function() {
                ue(e)
            }
            ) && ("complete" === document.readyState ? i() : window.addEventListener("load", i, !1))))
        }
          , le = parseInt(U("debug"), 10);