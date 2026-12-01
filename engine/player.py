"""Draw a footballer as a detailed, coloured SVG puppet: front, back or side view.

    python player.py <out.svg> '<json spec>'

Spec (all optional except view):
    view      "front" | "back" | "side"
    skin      "#f0c3a0"          hair  "#7a4e2b"      style "short" | "buzz" | "curly" | "quiff" | "long"
    shirt     "#d62f3a"          stripes ["#a50044", "#004d98"] (vertical stripes over the shirt)
    trim      "#ffffff"          shorts "#f4f5f7"     socks "#d62f3a"   boots "#16171b"
    number    "9"                name  "KANE" (back view, arched above the number)   numcolor "#ffffff"
    beard     true               (stubble on the jaw, front and side)

Front view has moods "cheer" (arms up, open grin) and "normal"; back view "cheer" and "normal";
side view "run". The figure's feet sit at the bottom centre of the 300x700 viewBox, as the
story/podium/figure scenes expect.
"""
import json
import sys

INK = "#14161a"


def shade(hex_color, k=0.72):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r * k), int(g * k), int(b * k))


def lighten(hex_color, k=0.35):
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#%02x%02x%02x" % (int(r + (255 - r) * k), int(g + (255 - g) * k), int(b + (255 - b) * k))


def S(fill, w=4):
    return f'fill="{fill}" stroke="{INK}" stroke-width="{w}" stroke-linejoin="round"'


def tube(d, outer, color):
    return (f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="{outer}" stroke-linecap="round" stroke-linejoin="round"/>'
            f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{outer - 9}" stroke-linecap="round" stroke-linejoin="round"/>')


class Player:
    def __init__(self, spec):
        self.v = spec.get("view", "front")
        self.skin = spec.get("skin", "#f0c3a0")
        self.skin_d = shade(self.skin, 0.82)
        self.hair = spec.get("hair", "#7a4e2b")
        self.hair_l = lighten(self.hair, 0.3)
        self.style = spec.get("style", "short")
        self.shirt = spec.get("shirt", "#d62f3a")
        self.shirt_d = shade(self.shirt)
        self.stripes = spec.get("stripes")
        self.trim = spec.get("trim", "#ffffff")
        self.shorts = spec.get("shorts", "#f4f5f7")
        self.socks = spec.get("socks", self.shirt)
        self.boots = spec.get("boots", "#16171b")
        self.number = str(spec.get("number", "9"))
        self.name = spec.get("name", "")
        self.numcolor = spec.get("numcolor", "#ffffff")
        self.beard = spec.get("beard", False)
        self.p = spec.get("id", "pl")  # prefix for ids, so several players can share one page

    # ---- shared parts -----------------------------------------------------------------
    def arm(self, shoulder, elbow, wrist):
        (sx, sy), (ex, ey), (wx, wy) = shoulder, elbow, wrist
        sleeve_end = ((sx + ex) / 2, (sy + ey) / 2)
        return (tube(f"M{sx} {sy}L{ex} {ey}L{wx} {wy}", 36, self.skin)
                + tube(f"M{sx} {sy}L{sleeve_end[0]} {sleeve_end[1]}", 42, self.shirt)
                + f'<circle cx="{sleeve_end[0]}" cy="{sleeve_end[1]}" r="17" fill="none" stroke="{self.trim}" stroke-width="5"/>'
                + f'<circle cx="{wx}" cy="{wy}" r="19" {S(self.skin)}/>')

    def legs(self):
        sk, so, bo = self.skin, self.socks, self.boots
        return (f'<ellipse cx="150" cy="690" rx="92" ry="10" fill="#000" opacity="0.35"/>'
                f'<path d="M100 462h44l-4 70h-38z" {S(sk)}/><path d="M156 462h44l-2 70h-38z" {S(sk)}/>'
                f'<path d="M100 526h42l-2 128h-38z" {S(so)}/><path d="M158 526h42l-2 128h-38z" {S(so)}/>'
                f'<path d="M101 548h40v12h-40zM159 548h40v12h-40z" fill="{self.trim}" stroke="{INK}" stroke-width="3"/>'
                f'<path d="M104 572h12v76h-12zM162 572h12v76h-12z" fill="{shade(so)}" opacity="0.5"/>'
                f'<path d="M96 650h48l2 26q-30 12-64 6l-4-14q8-14 18-18z" {S(bo)}/>'
                f'<path d="M156 650h48q10 4 18 18l-4 14q-34 6-64-6z" {S(bo)}/>'
                f'<path d="M104 660h30M166 660h30" stroke="#ffd23f" stroke-width="5" stroke-linecap="round"/>')

    def shorts_part(self):
        return (f'<path d="M82 400H218L230 474H160L150 452 140 474H70Z" {S(self.shorts)}/>'
                f'<path d="M190 404H218L230 474H196Z" fill="{shade(self.shorts, 0.85)}"/>'
                f'<path d="M82 404l-8 66M218 404l8 66" stroke="{self.trim}" stroke-width="6"/>')

    def shirt_body(self, back=False):
        p, body = self.p, "M84 214Q150 192 216 214L226 408Q150 420 74 408Z"
        out = f'<clipPath id="{p}_sh"><path d="{body}"/></clipPath><path d="{body}" {S(self.shirt)}/>'
        if self.stripes:
            w = 152 / (len(self.stripes) * 2)
            bars = "".join(f'<rect x="{74 + i * w:.1f}" y="190" width="{w:.1f}" height="230" fill="{self.stripes[i % len(self.stripes)]}"/>'
                           for i in range(int(152 / w) + 1))
            out += f'<g clip-path="url(#{p}_sh)">{bars}</g>'
        out += (f'<g clip-path="url(#{p}_sh)"><path d="M188 200L230 210L230 420L186 420Z" fill="#000" opacity="0.18"/></g>'
                f'<path d="{body}" fill="none" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/>'
                f'<path d="M84 214l-12 34M216 214l12 34" stroke="{self.trim}" stroke-width="6" stroke-linecap="round"/>')
        if back:
            out += f'<path d="M122 206Q150 216 178 206" fill="none" stroke="{self.trim}" stroke-width="9" stroke-linecap="round"/>'
        else:
            out += (f'<path d="M126 204L150 236L174 204" fill="none" stroke="{self.trim}" stroke-width="10" stroke-linejoin="round"/>'
                    f'<path d="M126 204L150 236L174 204" fill="none" stroke="{INK}" stroke-width="3"/>')
        return out

    def number_text(self, y, size):
        return (f'<text x="150" y="{y}" fill="{self.numcolor}" font-size="{size}" font-weight="700" text-anchor="middle" '
                f'stroke="{INK}" stroke-width="4" paint-order="stroke">{self.number}</text>')

    def hair_front(self):
        h, hl = self.hair, self.hair_l
        shapes = {
            "short": f'<path d="M88 118Q84 52 150 46Q218 52 212 118Q206 92 186 86Q170 70 146 76Q118 74 104 92Q94 100 88 118Z" {S(h)}/>'
                     f'<path d="M110 70q20-14 44-14M120 82q24-14 52-6M170 62q22 8 30 30" stroke="{hl}" stroke-width="5" fill="none" stroke-linecap="round"/>',
            "buzz": f'<path d="M92 110Q92 56 150 54Q208 56 208 110Q190 86 150 84Q110 86 92 110Z" fill="{h}" stroke="{INK}" stroke-width="3" opacity="0.92"/>',
            "quiff": f'<path d="M88 118Q80 70 112 50Q130 18 176 30Q214 44 212 118Q204 90 184 84Q166 66 140 72Q112 72 100 92Z" {S(h)}/>'
                     f'<path d="M118 52q30-24 60-14M126 66q30-18 62-6" stroke="{hl}" stroke-width="6" fill="none" stroke-linecap="round"/>',
            "curly": "".join(f'<circle cx="{x}" cy="{y}" r="{r}" {S(h, 3)}/>' for x, y, r in
                             ((96, 108, 20), (104, 80, 22), (124, 60, 24), (150, 52, 25), (176, 60, 24), (196, 80, 22), (204, 108, 20),
                              (126, 84, 18), (150, 76, 20), (174, 84, 18)))
                     + "".join(f'<path d="M{x - 8} {y}q8-8 16 0" stroke="{hl}" stroke-width="3" fill="none"/>' for x, y in ((124, 58), (150, 50), (176, 58), (104, 80), (196, 80))),
            "long": f'<path d="M86 230Q70 120 92 76Q118 40 150 42Q182 40 208 76Q230 120 214 230Q206 160 200 120Q190 90 150 84Q110 90 100 120Q94 160 86 230Z" {S(h)}/>'
                    f'<path d="M110 70q40-20 80 0" stroke="{hl}" stroke-width="5" fill="none"/>',
        }
        return shapes.get(self.style, shapes["short"])

    def hair_back(self):
        h, hl = self.hair, self.hair_l
        if self.style == "curly":
            return "".join(f'<circle cx="{x}" cy="{y}" r="{r}" {S(h, 3)}/>' for x, y, r in
                           ((98, 110, 22), (108, 78, 24), (130, 58, 25), (150, 50, 26), (170, 58, 25), (192, 78, 24), (202, 110, 22),
                            (110, 140, 22), (190, 140, 22), (130, 120, 26), (150, 100, 28), (170, 120, 26), (150, 150, 24)))
        if self.style == "long":
            return f'<path d="M84 240Q70 110 100 64Q150 30 200 64Q230 110 216 240Q150 252 84 240Z" {S(h)}/>'
        if self.style == "buzz":
            return f'<path d="M92 118Q90 58 150 54Q210 58 208 118Q206 168 182 182H118Q94 168 92 118Z" fill="{h}" stroke="{INK}" stroke-width="3"/>'
        return (f'<path d="M90 120Q86 52 150 46Q214 52 210 120Q206 160 186 178Q150 170 114 178Q94 160 90 120Z" {S(h)}/>'
                f'<path d="M116 80q34-20 68 0M110 112q40-16 80 0M118 146q32-10 64 0" stroke="{hl}" stroke-width="5" fill="none" stroke-linecap="round"/>')

    def head_front(self):
        sk, skd = self.skin, self.skin_d
        out = (f'<path d="M132 176h36v34q-18 10-36 0z" {S(sk)}/>'
               f'<ellipse cx="91" cy="126" rx="12" ry="18" {S(sk)}/><ellipse cx="209" cy="126" rx="12" ry="18" {S(sk)}/>'
               f'<path d="M92 118q-8-60 58-66q66 6 58 66q4 46-24 66q-14 10-34 10t-34-10q-28-20-24-66z" {S(sk)}/>'
               f'<path d="M182 82q24 30 18 76q-6 22-22 30q14-28 4-106z" fill="{skd}" opacity="0.8"/>'
               f'<path d="M150 128q-4 22 2 30q6 2 10-2" fill="none" stroke="{skd}" stroke-width="5" stroke-linecap="round"/>')
        if self.beard:
            out += f'<path d="M102 150q10 40 48 44q38-4 48-44q-6 30-48 34q-42-4-48-34z" fill="{self.hair}" opacity="0.55"/>'
        out += self.hair_front()
        brows = f'stroke="{shade(self.hair, 0.8)}" stroke-width="7" stroke-linecap="round"'
        out += (f'<g id="mood-cheer"><path d="M110 124q14-8 28 0M162 124q14-8 28 0" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/>'
                f'<path d="M110 104l26 6M190 104l-26 6" {brows}/>'
                f'<path d="M118 162q32 34 64 0z" fill="#6b2323" stroke="{INK}" stroke-width="4" stroke-linejoin="round"/><path d="M126 166h48" stroke="#fff" stroke-width="7"/></g>'
                f'<g id="mood-normal"><ellipse class="eye" cx="124" cy="126" rx="9" ry="10" fill="#fff" stroke="{INK}" stroke-width="3"/><circle cx="126" cy="128" r="5" fill="{INK}"/>'
                f'<ellipse class="eye" cx="176" cy="126" rx="9" ry="10" fill="#fff" stroke="{INK}" stroke-width="3"/><circle cx="178" cy="128" r="5" fill="{INK}"/>'
                f'<path d="M110 106l26 4M190 106l-26 4" {brows}/><path d="M128 170q22 14 44 0" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/></g>')
        return out

    # ---- views --------------------------------------------------------------------------
    def front(self):
        arms = (f'<g id="mood-cheer">{self.arm((92, 224), (56, 160), (48, 82))}{self.arm((208, 224), (244, 160), (252, 82))}</g>'
                f'<g id="mood-normal">{self.arm((90, 226), (72, 318), (78, 396))}{self.arm((210, 226), (228, 318), (222, 396))}</g>')
        return self.legs() + self.shorts_part() + arms + self.shirt_body() + self.number_text(350, 108) + self.head_front()

    def back(self):
        p = self.p
        # "lift": both hands hold the golden ball high over the head
        ball = (f'<radialGradient id="{p}_gb" cx="0.38" cy="0.32" r="0.75"><stop offset="0" stop-color="#fff6c8"/>'
                f'<stop offset="0.45" stop-color="#ffcf4a"/><stop offset="1" stop-color="#b8740a"/></radialGradient>'
                f'<circle cx="150" cy="-30" r="86" fill="#ffd23f" opacity="0.14"/>'
                f'<path d="M126 20h48l6 14h-60z" fill="#2a2010" stroke="{INK}" stroke-width="3"/>'
                f'<circle cx="150" cy="-30" r="54" fill="url(#{p}_gb)" stroke="#5a3d05" stroke-width="4"/>'
                f'<path d="M150 -48l17 12-6 20h-22l-6-20z" fill="none" stroke="#8a5a08" stroke-width="4"/>'
                f'<path d="M150 -48v-34M167 -36l30-10M161 -16l18 26M139 -16l-18 26M133 -36l-30-10" stroke="#8a5a08" stroke-width="4"/>')
        arms = (f'<g id="mood-cheer">{self.arm((92, 224), (56, 160), (48, 82))}{self.arm((208, 224), (244, 160), (252, 82))}</g>'
                f'<g id="mood-normal">{self.arm((90, 226), (72, 318), (78, 396))}{self.arm((210, 226), (228, 318), (222, 396))}</g>'
                f'<g id="mood-lift">{self.arm((92, 224), (70, 136), (122, 34))}{self.arm((208, 224), (230, 136), (178, 34))}{ball}</g>')
        name = ""
        if self.name:
            size = min(30, int(165 / max(4, len(self.name))))
            name = (f'<path id="{p}_arc" d="M70 274Q150 242 230 274" fill="none"/>'
                    f'<text font-size="{size}" font-weight="700" fill="{self.numcolor}" stroke="{INK}" stroke-width="3" paint-order="stroke" letter-spacing="2">'
                    f'<textPath href="#{p}_arc" startOffset="50%" text-anchor="middle">{self.name}</textPath></text>')
        head = (f'<path d="M132 176h36v34q-18 10-36 0z" {S(self.skin)}/>'
                f'<ellipse cx="91" cy="126" rx="12" ry="18" {S(self.skin)}/><ellipse cx="209" cy="126" rx="12" ry="18" {S(self.skin)}/>'
                f'<path d="M92 118q-8-60 58-66q66 6 58 66q4 46-24 66q-14 10-34 10t-34-10q-28-20-24-66z" {S(self.skin)}/>'
                + self.hair_back())
        return self.legs() + self.shorts_part() + arms + self.shirt_body(back=True) + name + self.number_text(385, 120) + head

    def side(self):
        sk, skd, sh, shd = self.skin, self.skin_d, self.shirt, self.shirt_d
        far_leg = tube("M146 460L118 560L86 640", 40, sk) + tube("M112 580L86 640", 40, self.socks) + f'<path d="M58 634l36-6 8 20-44 8z" {S(self.boots)}/>'
        near_leg = tube("M156 460L196 540L188 640", 42, sk) + tube("M194 566L188 640", 42, self.socks) + f'<path d="M168 632h44q14 6 16 22h-62z" {S(self.boots)}/>'
        shorts = f'<path d="M118 400H192L208 476Q176 486 150 470L128 484Q110 470 112 440Z" {S(self.shorts)}/>'
        far_arm = tube("M168 230L206 300L240 268", 34, shd) + f'<circle cx="240" cy="268" r="17" {S(skd)}/>'
        near_arm = tube("M140 230L104 306L72 344", 38, sh) + tube("M110 300L72 344", 34, sk) + f'<circle cx="72" cy="344" r="18" {S(sk)}/>'
        body = f'<path d="M116 214Q160 196 196 220L202 408Q160 416 114 408Z" {S(sh)}/>'
        if self.stripes:
            body += f'<path d="M140 210V410M168 206V410" stroke="{self.stripes[-1]}" stroke-width="14"/>'
        body += f'<path d="M116 214Q160 196 196 220L202 408Q160 416 114 408Z" fill="none" stroke="{INK}" stroke-width="4"/>'
        body += f'<path d="M176 220l20 0" stroke="{self.trim}" stroke-width="8" stroke-linecap="round"/>'
        head = (f'<path d="M140 176h32v34q-16 8-32 0z" {S(sk)}/>'
                f'<path d="M112 120q-4-62 56-66q58 4 56 62l14 24-12 6q2 30-18 46q-18 12-46 8q-34-8-48-40z" {S(sk)}/>'
                f'<ellipse cx="146" cy="128" rx="12" ry="18" {S(sk)}/>'
                f'<ellipse class="eye" cx="200" cy="118" rx="7" ry="9" fill="#fff" stroke="{INK}" stroke-width="3"/><circle cx="203" cy="119" r="4" fill="{INK}"/>'
                f'<path d="M188 96l26 4" stroke="{shade(self.hair, 0.8)}" stroke-width="7" stroke-linecap="round"/>'
                f'<path d="M198 166q14 4 22-6" stroke="{INK}" stroke-width="5" fill="none" stroke-linecap="round"/>')
        if self.beard:
            head += f'<path d="M150 160q20 34 62 14q-4 14-26 22q-30 6-36-36z" fill="{self.hair}" opacity="0.55"/>'
        hair = {
            "curly": "".join(f'<circle cx="{x}" cy="{y}" r="{r}" {S(self.hair, 3)}/>' for x, y, r in
                             ((120, 100, 22), (130, 72, 24), (156, 56, 24), (184, 58, 22), (206, 76, 18), (118, 130, 18))),
            "long": f'<path d="M108 210Q96 110 130 66Q170 42 214 76Q190 70 168 84Q140 110 140 210Z" {S(self.hair)}/>',
            "buzz": f'<path d="M112 116Q114 58 168 56Q212 58 222 96Q190 80 150 92Q126 102 112 116Z" fill="{self.hair}" stroke="{INK}" stroke-width="3"/>',
        }.get(self.style, f'<path d="M108 130Q100 52 168 50Q220 54 226 96Q200 78 176 84Q150 88 140 110Q130 124 128 150Q112 150 108 130Z" {S(self.hair)}/>'
                          f'<path d="M140 64q40-12 70 10" stroke="{self.hair_l}" stroke-width="5" fill="none" stroke-linecap="round"/>')
        moods = f'<g id="mood-run">{far_leg}{far_arm}{shorts}{near_leg}{body}{near_arm}{head}{hair}</g>'
        return f'<ellipse cx="150" cy="690" rx="96" ry="10" fill="#000" opacity="0.35"/>' + moods

    def svg(self):
        inner = {"front": self.front, "back": self.back, "side": self.side}[self.v]()
        return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 700">{inner}</svg>'


if __name__ == "__main__":
    out, spec = sys.argv[1], json.loads(sys.argv[2])
    open(out, "w", encoding="utf-8").write(Player(spec).svg())
    print("wrote", out)
