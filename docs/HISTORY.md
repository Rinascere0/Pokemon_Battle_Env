# 开发历史（原作者的更新记录，2022–2025）

原作者在 README 里记的开发笔记，原样搬到这里：加了什么（【Add】）、打算做什么（【Todo】，✔ 表示当时做完了）、要修什么（【ToFix】）。日期和条目的顺序、写法都没有改，只是把每个日期变成一个小标题。

这些是当时的记录，没有逐条核对过现在是否仍然成立，其中有些机制后来查出来有问题（比如 Nightmare、Shield Dust）。2026-11 起的修复记在 [`CHANGELOG.md`](CHANGELOG.md)，已知还没修的问题在 [`PENDING_ISSUES.md`](PENDING_ISSUES.md)。

---

### 2023.6.3
【Add】\
Guardian of Alola
Dark Aura
Fairy Aura
Stance Change

【Todo】\
Primordial Sea
Desolate Land
Delta Stream

### 2022.9.26
【Todo】\
end game upon vs/ut kill foe 

### 2022.4.30

【Add】\
Base physical/special moves\
Spikes (add and effect)

【Todo】\
✔defog \
✔rapid spin\
✔leech seed\
✔knock off\ ✔status moves fail after taunt\
✔contrary\
✔counter\
✔mirror coat\
✔U-turn\
✔volt switch

### 2022.5.1

【Add】\
weather, ability & stop\
terrain, ability & stop\    
terrain seeds\
pressure\
pp\
protect\
hidden power\
unburden\
use item\
acrobatics\
rocky helmet & rough skin\
beast boost\
soul heart\
air balloon \
focus sash

【Todo】\
✔download \
✔anticipation\
✔unnerve\
✔intimidate\
✔frisk\
✔trace\
✔silvally\
✔arceus\
✔match-up switch-\
is to ==

### 2022.5.2

【Add】\
Justified\
Steadfast\
Fake Out\
First Impression

【Todo】\
✔Trick\
✔Sucker Punch\
✔Pain Split\
✔Choice Items

【ToFix】\
✔Faint over and over!

### 2022.5.3

【Todo】\
✔Own Tempo\
✔Vital Spirit\
✔Healing Wish\
✔Synthesis\
✔Water Bubble\
✔Skill Link

### 2022.5.4

【Add】\
Mega

【Todo】\
✔Roost\
✔Z-move\
✔Ability log in utils\
✔Berry\
✔struggle\
✔Ditto

### 2022.5.5

【Add】\
heal bell\
vstatus\
black sludge\
magic guard\
confusion hit self\
Infiltrator\
light screen reflect\
confusion hit\
brick break wall\
nightmare

【Todo】\
✔Gravity [immue judge]\
✔sleep talk

### 2022.5.6

【Add】\
all gen7 ou abilities\
water shuriken ash\
mega seq

【Todo】\
破格时机

### 2022.5.7

【Add】\
Prankster\
natural cure

【Todo】\
✔wish\
✔roar\
✔change move type before effecting\
✔z move not effected by skin

【ToFix】\
Wrong struggle

### 2022.5.8

【Add】\
Arceus Z Inner Focus\
moxie\
magician, pickpocket\
heatproof\
gooey\
insomnia\
weak armor\
rock head\
heavy/light metal\
Poison Touch\
Shield dust\
oblivious\
Illusion\
Emergency Exit

【ToFix】\
✔Partiallytrapped\
✔mind blown\
✔damp

### 2022.5.9

【Add】\
Arranged code

【Todo】\
✔Natural Gift\
Soak etc.

### 2022.5.11

【Todo】\
embargo log

【ToFix】\
subsitute judge->whether damaged dealt to true body

### 2022.5.13

【Todo】\
✔Cloud Nine

### 2022.7.23

【Add】\
heartswap
powerswap
guardswap
speedswap

【ToFix】\
landorus switch on bug(maybe alakazam trace bug?fixed)

### 2025.6.2

【Add】\
(new branch server)Split out client code which only interactive with game object\
Fix alakazam trace bug

### 2025.6.5

【Add】\
(new branch online)Built server and client for online gaming, compatible with current modes

【ToFix】\
✔foe pivot still display when fainted

### 2025.6.5

【Add】\
server support multi-games

【ToFix】\
✔client disconnect(socket peer port changes every connection)\
✔black HP bar before game start

### 2025.6.11

【Add】\
enable login and reconnect
enable redis store userinfo and log

【ToFix】\
1. Solar Beam 2nd round can use z-move\
2. thunder punch and paralyse elec-mons\
3. login after game finished still in last game\
4. magic guard no status(e.g burn) hp loss but hurt log
