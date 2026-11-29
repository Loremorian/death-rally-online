import tkinter as tk
from tkinter import ttk
from .settings import TRACKS, CARS


class Rooms:
    def __init__(self, parent, send, scores, disconnect):
        self.window=tk.Toplevel(parent)
        self.window.title("Death Rally — комнаты")
        self.window.protocol("WM_DELETE_WINDOW",disconnect)
        body=ttk.Frame(self.window,padding=12)
        body.pack(fill="both",expand=True)
        self.table=ttk.Treeview(body,columns=("map","drivers","phase"),height=9,selectmode="browse")
        self.table.heading("#0",text="Комната")
        for key,caption,width in (("map","Трасса",110),("drivers","Игроки",65),("phase","Состояние",95)):
            self.table.heading(key,text=caption)
            self.table.column(key,width=width)
        self.table.pack(fill="both",expand=True)
        def join(*_):
            selected=self.table.selection()
            if selected:
                send(dict(type="join",room=selected[0]))
        self.table.bind("<Double-1>",join)
        self.table.bind("<Return>",join)
        row=ttk.Frame(body)
        row.pack(fill="x",pady=(8,0))
        ttk.Label(row,text="Название").pack(side="left")
        self.title=tk.StringVar()
        ttk.Entry(row,textvariable=self.title,width=19).pack(side="left",padx=4)
        ttk.Button(row,text="Создать",command=lambda:send(dict(type="create",title=self.title.get()))).pack(side="left")
        ttk.Button(row,text="Войти",command=join).pack(side="left",padx=4)
        ttk.Button(row,text="Рейтинги",command=scores).pack(side="left")
        self.info=ttk.Label(body)
        self.info.pack(anchor="w")

    def update(self, rooms):
        selection=self.table.selection()
        self.table.delete(*self.table.get_children())
        phases={"waiting":"Ожидание","countdown":"Старт","racing":"Гонка"}
        for r in rooms:
            self.table.insert("","end",iid=r["id"],text=r["title"],
                              values=("Random" if "-random" in r.get("room_type","") else TRACKS[r["track"]-1],f"{r['players']}/4",phases[r["state"]]))
        if selection and self.table.exists(selection[0]):
            self.table.selection_set(selection[0])
        self.info.configure(text="" if rooms else "Комнат пока нет. Создайте первую.")


class Scores:
    def __init__(self, parent, send, track, car):
        self.window=tk.Toplevel(parent)
        self.window.title("Death Rally — рейтинги")
        self.send=send
        tabs=ttk.Notebook(self.window)
        tabs.pack(fill="both",expand=True,padx=8,pady=8)
        self.tables=[]
        for title,column in (("Топ-100 по победам","Победы"),("Топ-15 по кругу","Время")):
            page=ttk.Frame(tabs,padding=6)
            tabs.add(page,text=title)
            if len(self.tables):
                filters=ttk.Frame(page)
                filters.pack(fill="x")
                self.track=ttk.Combobox(filters,values=TRACKS,state="readonly",width=14)
                self.car=ttk.Combobox(filters,values=CARS,state="readonly",width=14)
                self.track.current(track-1)
                self.car.current(car)
                for choice in (self.track,self.car):
                    choice.pack(side="left",padx=2,pady=4)
                    choice.bind("<<ComboboxSelected>>",self.refresh)
            table=ttk.Treeview(page,columns=("name","value"),height=15)
            for key,label,width in (("#0","Место",60),("name","Игрок",130),("value",column,95)):
                table.heading(key,text=label)
                table.column(key,width=width)
            scroll=ttk.Scrollbar(page,command=table.yview)
            table.configure(yscrollcommand=scroll.set)
            scroll.pack(side="right",fill="y")
            table.pack(fill="both",expand=True)
            self.tables.append(table)
        self.refresh()

    def refresh(self,*_):
        self.send(dict(type="leaders",track=self.track.current()+1,car=self.car.current()))

    def update(self,msg):
        if (msg["track"],msg["car"])!=(self.track.current()+1,self.car.current()):
            return
        for table,key in zip(self.tables,("wins","laps")):
            table.delete(*table.get_children())
            for place,(name,value) in enumerate(msg[key],1):
                if key=="laps":
                    value=f"{value//4200}:{value/70%60:06.3f}"
                table.insert("","end",text=place,values=(name,value))
