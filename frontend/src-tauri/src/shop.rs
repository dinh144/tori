use reqwest::{header, redirect::Policy, Client, Method, Url};
use serde::Serialize;
use serde_json::Value;
use std::time::Duration;

pub struct Shop {
    origin: String,
    client: Client,
}

#[derive(Serialize)]
pub struct ShopReply {
    status: u16,
    body: Value,
}

struct Route {
    query: &'static [&'static str],
    fields: &'static [&'static str],
    sale: bool,
}

fn store(value: &str) -> bool {
    value.bytes().all(|byte| byte.is_ascii_digit())
        && value.parse::<u32>().is_ok_and(|number| number > 0)
}

fn id(value: &str) -> bool {
    value.len() == 36 && value.bytes().enumerate().all(|(index, byte)| {
        if matches!(index, 8 | 13 | 18 | 23) { byte == b'-' } else { byte.is_ascii_hexdigit() }
    })
}

fn route(method: &Method, path: &str) -> Option<Route> {
    let segments: Vec<_> = path.strip_prefix('/')?.split('/').collect();
    let (query, fields, sale): (&[&str], &[&str], bool) = match (method.as_str(), segments.as_slice()) {
        ("GET", ["me"] | ["admin", "desk-stores"]) => (&[], &[], false),
        ("POST", ["auth", "login"]) => (&[], &["email", "password"], false),
        ("POST", ["auth", "two-step"]) => (&[], &["code"], false),
        ("POST", ["logout"]) => (&[], &[], false),
        ("GET", ["admin", "till", place]) if store(place) => (&["v"], &[], false),
        ("POST", ["admin", "till", place]) if store(place) => (&[], &["opening_vnd"], false),
        ("POST", ["admin", "till", place, shift, "close"]) if store(place) && id(shift) =>
            (&[], &["counted_vnd", "note"], false),
        ("GET", ["admin", "counter", place, "items"]) if store(place) => (&["q"], &[], false),
        ("GET", ["admin", "counter", place, "quote"]) if store(place) =>
            (&["locale", "sku", "quantity", "discount_code"], &[], false),
        ("GET", ["admin", "counter", place, "sales", key]) if store(place) && id(key) => (&[], &[], false),
        ("POST", ["admin", "counter", place, "sales"]) if store(place) =>
            (&[], &["locale", "lines", "discount_codes", "total_minor", "received_minor", "name", "email", "phone"], true),
        ("PUT", ["admin", "barcodes"]) => (&[], &["sku", "barcode"], false),
        ("GET", ["admin", "orders", order, "receipt"]) if id(order) => (&[], &[], false),
        _ => return None,
    };
    Some(Route { query, fields, sale })
}

impl Shop {
    pub fn new(origin: &str) -> Result<Self, &'static str> {
        let origin = origin.strip_suffix('/').unwrap_or(origin);
        let url = Url::parse(origin).map_err(|_| "configuration")?;
        if url.scheme() != "https" || url.origin().ascii_serialization() != origin {
            return Err("configuration");
        }
        Self::client(origin)
    }

    fn client(origin: &str) -> Result<Self, &'static str> {
        let mut builder = Client::builder()
            .redirect(Policy::none())
            .cookie_store(true)
            .no_proxy()
            .timeout(Duration::from_secs(15));
        // Installer smoke builds use an ephemeral CA for the loopback fixture.
        if let Some(pem) = option_env!("TORI_COUNTER_SMOKE_CA") {
            if origin != "https://127.0.0.1:18912" {
                return Err("configuration");
            }
            let ca = reqwest::Certificate::from_pem(pem.as_bytes()).map_err(|_| "configuration")?;
            builder = builder.tls_built_in_root_certs(false).add_root_certificate(ca);
        }
        let client = builder.build().map_err(|_| "configuration")?;
        Ok(Self { origin: origin.into(), client })
    }

    pub async fn request(
        &self, path: &str, method: &str, body: Option<&str>, sale_key: Option<&str>,
    ) -> Result<ShopReply, &'static str> {
        if path.len() > 8192 || path.contains(['#', '\\']) || path.bytes().any(|byte| byte.is_ascii_control()) {
            return Err("request");
        }
        let method = Method::from_bytes(method.as_bytes()).map_err(|_| "request")?;
        let raw_path = path.split_once('?').map_or(path, |(prefix, _)| prefix);
        let allowed = route(&method, raw_path).ok_or("request")?;
        let url = Url::parse(&format!("{}/api{path}", self.origin)).map_err(|_| "request")?;
        if url.query_pairs().any(|(key, _)| !allowed.query.contains(&key.as_ref())) {
            return Err("request");
        }
        let mut request = self.client.request(method, url)
            .header(header::ORIGIN, self.origin.as_str())
            .header(header::ACCEPT, "application/json");
        match (allowed.sale, sale_key) {
            (true, Some(key)) if id(key) => request = request.header("Idempotency-Key", key),
            (false, None) => (),
            _ => return Err("request"),
        }
        match body {
            Some(text) if !allowed.fields.is_empty() && text.len() <= 16_384 => {
                let value: Value = serde_json::from_str(text).map_err(|_| "request")?;
                let fields = value.as_object().ok_or("request")?;
                if fields.keys().any(|key| !allowed.fields.contains(&key.as_str())) {
                    return Err("request");
                }
                request = request.json(&value);
            }
            None if allowed.fields.is_empty() => (),
            _ => return Err("request"),
        }
        let mut response = request.send().await.map_err(|_| "connection")?;
        let status = response.status();
        if status.is_redirection() {
            return Err("redirect");
        }
        let body = if status.as_u16() == 204 {
            Value::Null
        } else {
            let mut bytes = Vec::new();
            while let Some(chunk) = response.chunk().await.map_err(|_| "connection")? {
                if bytes.len() + chunk.len() > 1_048_576 { return Err("response"); }
                bytes.extend_from_slice(&chunk);
            }
            let decoded: Value = match serde_json::from_slice(&bytes) {
                Ok(decoded) => decoded,
                Err(_) if status.is_server_error() => Value::Null,
                Err(_) => return Err("response"),
            };
            if status.is_success() {
                decoded
            } else if let Some(code) = decoded.pointer("/detail/code").and_then(Value::as_str) {
                serde_json::json!({"detail": {"code": code}})
            } else {
                Value::Null
            }
        };
        Ok(ShopReply { status: status.as_u16(), body })
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::{io::{BufRead, BufReader, Write}, net::TcpListener, thread};

    #[test]
    fn origin_must_be_one_canonical_https_origin() {
        assert!(Shop::new("https://shop.test:9443").is_ok());
        assert_eq!(Shop::new("https://shop.test:9443/").unwrap().origin, "https://shop.test:9443");
        for invalid in ["http://shop.test", "https://shop.test//", "https://shop.test/path/", "https://shop.test:443", "https://user@shop.test", "https://shop.test?x=1/"] {
            assert!(Shop::new(invalid).is_err(), "{invalid}");
        }
    }

    #[test]
    fn only_counter_method_and_path_pairs_are_allowed() {
        assert!(route(&Method::GET, "/admin/counter/1/items").is_some());
        assert!(route(&Method::POST, "/admin/counter/1/sales").is_some());
        for path in ["//shop.test/me", "https://shop.test/me", "/admin/till/../me", "/admin/till/%2fme", "/admin/orders", "/admin/till/0", "/auth/login"] {
            assert!(route(&Method::GET, path).is_none(), "{path}");
        }
        assert!(route(&Method::DELETE, "/admin/counter/1/sales").is_none());
        assert_eq!(route(&Method::POST, "/auth/two-step").unwrap().fields, &["code"]);
        assert!(route(&Method::GET, "/auth/two-step").is_none());
    }

    #[test]
    fn redirect_does_not_forward_the_request_or_expose_headers() {
        for foreign in [false, true] {
            let server = TcpListener::bind("127.0.0.1:0").unwrap();
            let destination = TcpListener::bind("127.0.0.1:0").unwrap();
            let origin = format!("http://{}", server.local_addr().unwrap());
            let location = if foreign {
                format!("http://{}/api/me", destination.local_addr().unwrap())
            } else {
                "/api/me".into()
            };
            let expected_origin = origin.clone();
            let reply = thread::spawn(move || {
                let (mut stream, _) = server.accept().unwrap();
                stream.set_read_timeout(Some(Duration::from_secs(5))).unwrap();
                let mut lines = BufReader::new(&mut stream).lines();
                assert_eq!(lines.next().unwrap().unwrap(), "GET /api/me HTTP/1.1");
                assert!(lines.map(Result::unwrap).take_while(|line| !line.is_empty())
                    .any(|line| line == format!("origin: {expected_origin}")));
                write!(stream, "HTTP/1.1 307 Temporary Redirect\r\nLocation: {location}\r\nSet-Cookie: ignored=example; Path=/\r\nContent-Length: 0\r\nConnection: close\r\n\r\n").unwrap();
                server.set_nonblocking(true).unwrap();
                server
            });
            let shop = Shop::client(&origin).unwrap();
            let result = tauri::async_runtime::block_on(shop.request("/me", "GET", None, None));
            assert!(matches!(result, Err("redirect")));
            for listener in [reply.join().unwrap(), destination] {
                listener.set_nonblocking(true).unwrap();
                assert!(matches!(listener.accept(), Err(error) if error.kind() == std::io::ErrorKind::WouldBlock));
            }
        }
    }
}
