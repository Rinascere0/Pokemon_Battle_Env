"""Read Pokémon Essentials' ``PkmnAnimations.rxdata`` without Ruby: a Ruby Marshal (4.8) dump read as data.

The file is a table of ``PBAnimation`` records.  What ``tools/anim_import.py`` reads of one is kept in its
instance variables (``array``: the frames, ``name``, ``graphic``, ``timing``, ``hue``), so that is what this
reader hands back: the values as plain Python (``None``, ``bool``, ``int``, ``float``, ``str``, ``list``,
``dict``) and an object with ``ivars`` for everything that had instance variables (a record is a subclass of
``Array``, hence ``value`` for the array it is and ``ivars`` for what it carries besides).

Marshal data is read as data only; nothing in it is executed.  Covers nil/true/false, integers (Fixnum and
Bignum), floats, strings, symbols, arrays, hashes, objects with instance variables (also under a user class),
structs, links and symbol links, for the 4.8 container format Ruby 3 writes.

Usage: ``python -m tools.anim_rxdata <file.rxdata>`` prints how many records the table holds.
"""
import sys

ENC = 'utf-8'          # how strings are decoded; a reader that needs the bytes back sets it to 'latin-1'


class RObj:
    """An object: the name of its class and its instance variables."""
    __slots__ = ('cls', 'ivars')

    def __init__(self, cls, ivars):
        self.cls, self.ivars = cls, ivars

    def __repr__(self):
        return '<%s %r>' % (self.cls, self.ivars)


class RUserClass:
    """An instance of a subclass of a built-in: the built-in payload (``value``) plus the subclass ivars."""
    __slots__ = ('cls', 'value', 'ivars')

    def __init__(self, cls, value):
        self.cls, self.value, self.ivars = cls, value, {}

    def __repr__(self):
        return '<%s %r %r>' % (self.cls, self.value, self.ivars)


class MarshalReader:
    def __init__(self, data, symbols_as_objects):
        if data[:2] not in (b'\x04\x07', b'\x04\x08', b'\x04\x09'):
            raise ValueError('not a Marshal dump: %r' % data[:2])
        self.major, self.minor = data[0], data[1]
        self.d = data
        self.p = 2
        self.objects = []
        self.symbols = []
        self.symbols_as_objects = symbols_as_objects

    def byte(self):
        b = self.d[self.p]
        self.p += 1
        return b

    def take(self, n):
        s = self.d[self.p:self.p + n]
        self.p += n
        return s

    def long(self):
        """Marshal's packed integer: a byte under five counts the little-endian bytes that follow."""
        c = self.byte()
        if c == 0:
            return 0
        if 4 < c < 128:                      # 5..127: the value is the byte minus five
            return c - 5
        if c > 250:                          # 252..255: one to four bytes, negative
            return int.from_bytes(self.take(256 - c), 'little', signed=True)
        if c > 127:                          # 129..250: the value is the byte minus 251 (small negative)
            return c - 251
        return int.from_bytes(self.take(c), 'little')

    def register(self, obj):
        self.objects.append(obj)
        return obj

    def symbol(self):
        s = self.take(self.long()).decode(ENC, 'replace')
        self.symbols.append(s)
        if self.symbols_as_objects:
            self.objects.append(s)
        return s

    def read_ivars(self):
        return self.set_ivars(None)

    def set_ivars(self, obj):
        n = self.long()
        out = {}
        for _ in range(n):
            k = self.get()
            if not isinstance(k, str):
                raise ValueError('ivar key %r at %d' % (k, self.p))
            out[k.lstrip('@')] = self.get()
        if isinstance(obj, RObj):
            for k in ('__classname__', '__class__'):
                if k in out:
                    obj.cls = out.pop(k)
        if isinstance(obj, (RObj, RUserClass)):
            obj.ivars = out
        return obj

    def get(self):
        t = chr(self.byte())
        if t == '0':
            return None
        if t == 'T':
            return True
        if t == 'F':
            return False
        if t == 'i':
            return self.long()
        if t == ':':
            return self.symbol()
        if t == ';':
            return self.symbols[self.long()]
        if t == '"':
            return self.register(self.take(self.long()).decode(ENC, 'replace'))
        if t == 'I':                         # an encoding wrapper comes before what it wraps
            obj = self.get()
            self.set_ivars(obj)
            return obj
        if t == 'e':
            mod = self.get()
            obj = self.get()
            if hasattr(obj, 'ivars'):
                obj.ivars['__module__'] = mod
            return obj
        if t == '[':
            n = self.long()
            arr = self.register([])
            arr.extend(self.get() for _ in range(n))
            return arr
        if t == '{':
            n = self.long()
            h = self.register({})
            for _ in range(n):
                k = self.get()
                h[k] = self.get()
            return h
        if t == 'o':
            cls = self.get()
            obj = self.register(RObj(cls, {}))
            self.set_ivars(obj)
            return obj
        if t == 'C':                         # user class: a subclass of a built-in; its payload follows
            cls = self.get()
            value = self.get()
            obj = RUserClass(cls, value)
            obj.ivars = getattr(value, 'ivars', {})
            if self.objects and self.objects[-1] is value:
                self.objects[-1] = obj
            else:
                self.objects.append(obj)
            return obj
        if t == 'u':
            self.get()
            return self.register(self.take(self.long()))
        if t == 'U':
            cls = self.get()
            return self.register(RObj(cls, {'_usermarshal': self.get()}))
        if t == 'S':
            cls = self.get()
            n = self.long()
            self.get()
            return self.register(RObj(cls, {'_values': [self.get() for _ in range(n)]}))
        if t == 'c':
            return self.register(self.get())
        if t == 'l':                         # a Bignum: sign, then limbs of 16 bits
            sign = self.byte()
            digits = 0
            while True:
                ln = self.long()
                if ln == 0:
                    break
                digits <<= 16 * ln
                digits |= int.from_bytes(self.take(ln * 2), 'little')
            return sign * digits
        if t == 'f':
            return self.register(float(self.take(self.long()) or b'0'))
        if t == '/':
            self.long()
            return self.register(None)
        if t == '@':
            return self.objects[self.long()]
        raise ValueError('unknown type %r at %d' % (t, self.p - 1))


def load(path):
    """The table of records: a list of the ``PBAnimation`` records (``RUserClass`` with ``ivars``).

    Whether a symbol takes a place in the table of links depends on the Ruby that wrote the file, so both
    conventions are tried; the one that reads the file to its end is the right one."""
    with open(path, 'rb') as f:
        data = f.read()
    errors = []
    for flag in (True, False):
        r = MarshalReader(data, flag)
        try:
            top = r.get()
            if r.p != len(data):
                raise ValueError('%d of %d bytes read' % (r.p, len(data)))
            return top.ivars['array']
        except Exception as e:               # try the other registration convention for symbols
            errors.append('%s: %s (at %d)' % (flag, e, r.p))
    raise ValueError('; '.join(errors))


if __name__ == '__main__':
    records = load(sys.argv[1])
    print('%d records' % len(records))
