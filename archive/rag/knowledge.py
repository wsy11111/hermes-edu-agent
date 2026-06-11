"""
编程教育知识库 — 14 条预置数据，覆盖 Scratch + Python + AI 通识.
"""

KNOWLEDGE_ITEMS = [
    # ── Scratch 基础 ──
    {
        "id": "scratch-001",
        "topic": "scratch",
        "concept": "Scratch界面",
        "keywords": ["scratch", "界面", "舞台", "角色", "积木区"],
        "content": "Scratch 界面分为四个区域：舞台（显示效果）、角色列表（管理角色）、积木区（编程指令）、代码区（拖拽拼积木）。",
        "difficulty": 1,
    },
    {
        "id": "scratch-002",
        "topic": "scratch",
        "concept": "运动积木",
        "keywords": ["移动", "旋转", "坐标", "x", "y"],
        "content": "运动积木控制角色移动。常用：移动(10)步、移到x:()y:()、面向(方向)、碰到边缘就反弹。Scratch 舞台坐标范围：x(-240到240)，y(-180到180)。",
        "difficulty": 1,
    },
    {
        "id": "scratch-003",
        "topic": "scratch",
        "concept": "循环与重复执行",
        "keywords": ["循环", "重复执行", "重复", "forever", "repeat"],
        "content": "Scratch有三种循环积木: 1) 重复执行(10)次——计数循环；2) 重复执行——无限循环（等同于 forever）；3) 重复执行直到<>——条件循环。配合变量使用效果更好。",
        "difficulty": 2,
    },
    {
        "id": "scratch-004",
        "topic": "scratch",
        "concept": "条件判断",
        "keywords": ["如果", "条件", "判断", "if", "else", "侦测"],
        "content": "条件判断积木：如果<>那么（单分支）、如果<>那么...否则（双分支）。搭配侦测积木（碰到颜色/角色/鼠标）实现游戏逻辑。",
        "difficulty": 2,
    },
    {
        "id": "scratch-005",
        "topic": "scratch",
        "concept": "变量和列表",
        "keywords": ["变量", "列表", "分数", "计时", "计数"],
        "content": "Scratch创建变量: 代码→变量→建立一个变量。可选'适用于所有角色'或'仅适用于当前角色'。变量值可以是数字或文字。列表相当于一个多行变量，适合存储排行榜。",
        "difficulty": 2,
    },
    {
        "id": "scratch-006",
        "topic": "scratch",
        "concept": "克隆",
        "keywords": ["克隆", "clone", "分身", "复制"],
        "content": "克隆积木可以复制角色。「当作为克隆体启动时」是克隆体的独立事件。注意：克隆体不会自动删除，需要用「删除此克隆体」。贪吃蛇的蛇身、子弹射击等场景都用到克隆。",
        "difficulty": 3,
    },
    {
        "id": "scratch-007",
        "topic": "scratch",
        "concept": "广播消息",
        "keywords": ["广播", "消息", "事件", "broadcast"],
        "content": "广播是Scratch角色间通信的方式。广播(消息1) → 当接收到(消息1) 执行对应代码。可以用来协调多个角色的行为，比如'游戏结束'广播给所有角色。",
        "difficulty": 3,
    },

    # ── Python 基础 ──
    {
        "id": "py-001",
        "topic": "python",
        "concept": "变量和数据类型",
        "keywords": ["变量", "字符串", "数字", "类型", "int", "str", "float"],
        "content": "Python 变量无需声明类型：name = '小明'（字符串），age = 10（整数），score = 98.5（浮点数）。变量名区分大小写，不能以数字开头。",
        "difficulty": 1,
    },
    {
        "id": "py-002",
        "topic": "python",
        "concept": "for循环",
        "keywords": ["for", "循环", "range", "遍历", "列表循环"],
        "content": "for循环: for i in range(5): print(i)  # 输出0,1,2,3,4。range(start, stop, step) 可指定起止和步长。for item in list 直接遍历列表元素。",
        "difficulty": 1,
    },
    {
        "id": "py-003",
        "topic": "python",
        "concept": "while循环",
        "keywords": ["while", "条件循环", "死循环", "无限"],
        "content": "while循环: while condition: 执行代码。注意要设置退出条件，否则会死循环。示例: count=1; while count<=10: print(count); count+=1",
        "difficulty": 2,
    },
    {
        "id": "py-004",
        "topic": "python",
        "concept": "if条件判断",
        "keywords": ["if", "else", "elif", "条件", "判断"],
        "content": "if-elif-else: score=85; if score>=90: grade='A' elif score>=80: grade='B' else: grade='C'。注意缩进必须一致，推荐4个空格。",
        "difficulty": 1,
    },
    {
        "id": "py-005",
        "topic": "python",
        "concept": "列表操作",
        "keywords": ["列表", "list", "数组", "append", "索引"],
        "content": "列表(list)是有序可变集合: fruits=['apple','banana','orange']。访问: fruits[0]→'apple'。追加: fruits.append('grape')。切片: fruits[0:2]→前两个。",
        "difficulty": 2,
    },
    {
        "id": "py-006",
        "topic": "python",
        "concept": "函数定义",
        "keywords": ["函数", "function", "def", "参数", "返回值", "return"],
        "content": "函数用def定义: def greet(name): return f'你好, {name}!'。调用: greet('小明')。参数可以有默认值: def add(a, b=1): return a+b。",
        "difficulty": 2,
    },

    # ── AI 通识 ──
    {
        "id": "ai-001",
        "topic": "ai",
        "concept": "什么是AI",
        "keywords": ["AI", "人工智能", "机器学习", "什么是"],
        "content": "AI（人工智能）是让计算机模拟人类智能的技术。机器学习是AI的重要分支——不是直接写规则，而是让计算机从数据中学习规律。就像教小孩认字，不是把所有字的组合都告诉TA，而是让TA看多了自然学会。",
        "difficulty": 3,
    },
]
